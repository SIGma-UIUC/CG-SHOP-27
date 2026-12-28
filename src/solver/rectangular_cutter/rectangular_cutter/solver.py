"""PR #21's time-indexed CP-SAT model, extended to prescribed open endpoints.

Adapted from 3thanv/CG-SHOP-27-fork implementation_2, commit ae27f419.
Both the original closed-tour entry point and rectangle routing use this model.
"""

from dataclasses import dataclass
from math import isfinite
from typing import Iterable

from ortools.sat.python import cp_model

from cgshop2027_pyutils.grid import rasterize, rasterize_ring
from cgshop2027_pyutils.schemas import CGSHOP2027Instance, CGSHOP2027Solution, CutterTour, Point
from cgshop2027_pyutils.verify import check_for_errors

MAX_DURATION = 50.0


class ExactCoverageError(TimeoutError):
    """An exact result could not be obtained within the configured limits."""


@dataclass(frozen=True)
class CoveragePath:
    """An open path includes both endpoints; it is not implicitly closed."""

    points: tuple[Point, ...]
    length: int
    optimal: bool = True
    status: str = "OPTIMAL"
    best_bound: float | None = None
    wall_time: float = 0.0

    def tour(self) -> CutterTour:
        if not self.points or self.points[0] != self.points[-1]:
            raise ValueError("An open coverage path cannot be returned as a closed tour")
        points = self.points[:-1] if len(self.points) > 1 else self.points
        return CutterTour(x=[x for x, _ in points], y=[y for _, y in points])


def _points(values: Iterable[Point], name: str) -> set[Point]:
    cells = set(values)
    if not cells or any(len(p) != 2 or any(type(v) is not int for v in p) for p in cells):
        raise ValueError(f"{name} must contain integer coordinate pairs")
    return cells


def _center_candidates(region_cells: set[Point], cutter_cells: set[Point],
                       endpoints: tuple[Point, ...], max_positions: int):
    # As in PR #21, covering centers are target_cell - cutter_offset. Endpoints
    # can lie outside that box and must participate in its bounds as well.
    min_x = min(x for x, _ in region_cells) - max(x for x, _ in cutter_cells)
    max_x = max(x for x, _ in region_cells) - min(x for x, _ in cutter_cells)
    min_y = min(y for _, y in region_cells) - max(y for _, y in cutter_cells)
    max_y = max(y for _, y in region_cells) - min(y for _, y in cutter_cells)
    if endpoints:
        min_x, max_x = min(min_x, *(x for x, _ in endpoints)), max(max_x, *(x for x, _ in endpoints))
        min_y, max_y = min(min_y, *(y for _, y in endpoints)), max(max_y, *(y for _, y in endpoints))
    count = (max_x - min_x + 1) * (max_y - min_y + 1)
    if count > max_positions:
        raise ExactCoverageError(f"Movement grid has {count} positions; limit is {max_positions}")
    centers = [(x, y) for x in range(min_x, max_x + 1) for y in range(min_y, max_y + 1)]
    center_index = {center: i for i, center in enumerate(centers)}
    cell_coverage = {
        (x, y): [center_index[x - dx, y - dy] for dx, dy in sorted(cutter_cells)]
        for x, y in sorted(region_cells)
    }
    return centers, cell_coverage


def _allowed_transitions(centers: list[Point]) -> list[tuple[int, int, int]]:
    center_index = {center: i for i, center in enumerate(centers)}
    transitions = []
    for start, (x, y) in enumerate(centers):
        for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            end = center_index.get(neighbor)
            if end is not None:
                transitions.append((start, end, 1))
    return transitions + [(center, center, 0) for center in range(len(centers))]


def _sweep_walk(region: set[Point], cutter: set[Point],
                start: Point | None, end: Point | None) -> list[Point]:
    """A feasible incumbent bounds the horizon without excluding better paths.

    Sweep the region's bounding box using one cutter cell as the anchor.
    Every target is covered at its corresponding placement, even for holes or
    disconnected cutters. Try both axes and directions to shorten connectors.
    """
    xs = list(range(min(x for x, _ in region), max(x for x, _ in region) + 1))
    ys = list(range(min(y for _, y in region), max(y for _, y in region) + 1))
    best = None
    for columns, rows, transpose in ((xs, ys, False), (ys, xs, True)):
        for horizontal in (columns, columns[::-1]):
            for vertical in (rows, rows[::-1]):
                sweep = [(y, x) if transpose else (x, y)
                         for i, y in enumerate(vertical)
                         for x in (horizontal if i % 2 == 0 else horizontal[::-1])]
                for dx, dy in sorted(cutter):
                    points = [(x - dx, y - dy) for x, y in sweep]
                    first = points[0] if start is None else start
                    last = first if end is None else end
                    length = (len(points) - 1
                              + sum(abs(a - b) for a, b in zip(first, points[0]))
                              + sum(abs(a - b) for a, b in zip(points[-1], last)))
                    if best is None or length < best[0]:
                        best = (length, first, points, last)
    _, first, sweep, last = best
    walk = [first]
    for target in (sweep[0], *sweep[1:], last):
        x, y = walk[-1]
        while x != target[0]:
            x += 1 if x < target[0] else -1
            walk.append((x, y))
        while y != target[1]:
            y += 1 if y < target[1] else -1
            walk.append((x, y))
    return walk


def solve_coverage(region_cells: Iterable[Point], cutter_cells: Iterable[Point], *,
                   start: Point | None = None, end: Point | None = None,
                   time_limit: float = MAX_DURATION, require_optimal: bool = True,
                   max_cells: int = 64, max_positions: int = 256) -> CoveragePath:
    """Solve the original closed problem, or a path when both endpoints are set.

    Cutter cells are offsets relative to its reference center. Equal fixed
    endpoints describe a closed walk; neither endpoint is silently rounded.
    """
    region = _points(region_cells, "Region")
    cutter = _points(cutter_cells, "Cutter")
    if not isfinite(time_limit) or time_limit <= 0:
        raise ValueError("Time limit must be finite and positive")
    if any(type(v) is not int or v < 1 for v in (max_cells, max_positions)):
        raise ValueError("Size limits must be positive integers")
    if len(region) > max_cells:
        raise ExactCoverageError(f"Region has {len(region)} cells; limit is {max_cells}")
    if (start is None) != (end is None):
        raise ValueError("Specify both start and end, or neither for a free-start closed tour")
    endpoints = () if start is None else (start, end)
    if endpoints:
        _points(endpoints, "Endpoints")
    centers, cell_coverage = _center_candidates(region, cutter, endpoints, max_positions)
    index = {center: i for i, center in enumerate(centers)}
    # A stationary covering placement proves the zero lower bound directly.
    if start == end:
        candidates = (start,) if start is not None else centers
        for point in candidates:
            if region <= {(point[0] + x, point[1] + y) for x, y in cutter}:
                return CoveragePath((point,), 0, best_bound=0.0)

    model = cp_model.CpModel()
    # A spanning-tree walk covers the complete movement grid. For fixed open
    # endpoints, traverse their tree path once and every other tree edge twice;
    # hence the original 2*(n-1) closed-walk horizon is also sufficient here.
    max_steps = max(1, 2 * (len(centers) - 1))
    incumbent = _sweep_walk(region, cutter, start, end)
    if len(incumbent) - 1 <= max_steps:
        max_steps = len(incumbent) - 1
    else:
        incumbent = None
    tour_length = model.new_int_var(0, max_steps, "tour_length")
    positions = [model.new_int_var(0, len(centers) - 1, f"pos_{step}")
                 for step in range(max_steps + 1)]
    is_moving = [model.new_bool_var(f"moving_{step}") for step in range(max_steps)]
    transitions = _allowed_transitions(centers)
    for step in range(max_steps):
        model.add_allowed_assignments([positions[step], positions[step + 1], is_moving[step]], transitions)
        if step:
            model.add(is_moving[step - 1] >= is_moving[step])
    for cell_index, covering_indices in enumerate(cell_coverage.values()):
        covered_steps = []
        valid_positions = [(center,) for center in covering_indices]
        for step, position in enumerate(positions):
            covered = model.new_bool_var(f"covered_{cell_index}_{step}")
            model.add_allowed_assignments([position], valid_positions).only_enforce_if(covered)
            covered_steps.append(covered)
        model.add(sum(covered_steps) >= 1)

    if start is None:
        final_position = positions[0]
    else:
        model.add(positions[0] == index[start])
        final_position = index[end]
    model.add(positions[max_steps] == final_position)
    model.add(sum(is_moving) == tour_length)
    model.add_element(tour_length, positions, final_position)
    model.minimize(tour_length)
    if incumbent is not None:
        model.add_hint(tour_length, max_steps)
        for position, point in zip(positions, incumbent):
            model.add_hint(position, index[point])
        for moving in is_moving:
            model.add_hint(moving, 1)

    backend = cp_model.CpSolver()
    backend.parameters.max_time_in_seconds = time_limit
    backend.parameters.num_search_workers = 1
    backend.parameters.random_seed = 0
    status = backend.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE) or (require_optimal and status != cp_model.OPTIMAL):
        raise ExactCoverageError(f"Coverage {start}->{end}: {backend.status_name(status)}; "
                                 "an exact local optimum was not proved" if require_optimal else
                                 f"No feasible coverage path: {backend.status_name(status)}")
    length = backend.value(tour_length)
    points = tuple(centers[backend.value(position)] for position in positions[:length + 1])
    visited = {index[point] for point in points}
    if (sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(points, points[1:])) != length
            or any(not visited.intersection(coverers) for coverers in cell_coverage.values())
            or (start is not None and (points[0] != start or points[-1] != end))
            or (start is None and points[0] != points[-1])):
        raise RuntimeError("Extracted path does not match the coverage model")
    return CoveragePath(points, length, status == cp_model.OPTIMAL, backend.status_name(status),
                        backend.best_objective_bound, backend.wall_time)


def solve(instance: CGSHOP2027Instance, *, time_limit: float = MAX_DURATION,
          require_optimal: bool = False, max_cells: int = 64,
          max_positions: int = 256) -> CGSHOP2027Solution:
    """Preserve PR #21's closed-tour API, including honest FEASIBLE metadata."""
    if instance.number_of_cutters != 1:
        raise ValueError("The exact solver requires exactly one cutter")
    cx, cy = instance.cutter_center
    path = solve_coverage(rasterize(instance.region_to_cover).cells(),
                          ((x - cx, y - cy) for x, y in rasterize_ring(instance.cutter).cells()),
                          time_limit=time_limit, require_optimal=require_optimal,
                          max_cells=max_cells, max_positions=max_positions)
    solution = CGSHOP2027Solution(instance_uid=instance.instance_uid, tours=[path.tour()], meta={
        "algorithm": "rectangular_cutter cp-sat", "optimal": path.optimal,
        "status": path.status, "best_bound": path.best_bound, "wall_time_seconds": path.wall_time,
    })
    errors = check_for_errors(instance, solution)
    if errors:
        raise RuntimeError(f"Solver produced an invalid closed tour: {errors}")
    return solution
