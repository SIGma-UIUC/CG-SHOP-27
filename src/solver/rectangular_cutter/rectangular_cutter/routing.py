"""Rectangle ordering, cached calls to the existing solver, and cyclic endpoint DP."""

from dataclasses import dataclass, replace
from functools import lru_cache
from math import isfinite
from typing import Iterable, Literal, NamedTuple, Protocol

from cgshop2027_pyutils.grid import CellSet
from cgshop2027_pyutils.schemas import CutterTour, Point

from .order import distance, visitation_order
from .solver import CoveragePath, ExactCoverageError, solve_coverage

type Bounds = tuple[int, int, int, int]
type MidpointPolicy = Literal["strict", "nearest"]


class RectangleLike(Protocol):
    x0: int
    y0: int
    x1: int
    y1: int


def _bounds(rectangle: Bounds | RectangleLike) -> Bounds:
    try:
        bounds = rectangle if type(rectangle) is tuple else (
            rectangle.x0, rectangle.y0, rectangle.x1, rectangle.y1)
    except AttributeError as error:
        raise ValueError("Use exclusive bounds (x0, y0, x1, y1) or partitioner rectangles") from error
    if len(bounds) != 4 or any(type(v) is not int for v in bounds):
        raise ValueError("Rectangle bounds must be four integers")
    x0, y0, x1, y1 = bounds
    if x1 <= x0 or y1 <= y0:
        raise ValueError("Rectangle must have positive width and height")
    return bounds


def _ports(bounds: Bounds, policy: MidpointPolicy) -> tuple[Point, ...]:
    x0, y0, x1, y1 = bounds
    points = []
    if policy == "nearest" or (y1 - y0) % 2 == 0:
        points.extend(((x0, (y0 + y1) // 2), (x1, (y0 + y1) // 2)))
    if policy == "nearest" or (x1 - x0) % 2 == 0:
        points.extend((((x0 + x1) // 2, y0), ((x0 + x1) // 2, y1)))
    if not points:
        raise ValueError("An odd-by-odd rectangle has no integer side midpoints; "
                         "change the partition or explicitly select midpoint_policy='nearest'")
    return tuple(dict.fromkeys(points))


def _cutter_cells(cutter: CellSet) -> tuple[Point, ...]:
    if cutter.mask.ndim != 2 or not len(cutter):
        raise ValueError("Cutter must be a nonempty two-dimensional CellSet")
    if any(type(v) is not int for v in cutter.origin):
        raise ValueError("Cutter origin must have integer coordinates relative to its center")
    return tuple(sorted(cutter.cells()))


@dataclass(frozen=True)
class ExactConfig:
    time_limit: float = 30.0
    max_cells: int = 64
    max_positions: int = 256
    cache_size: int = 128

    def __post_init__(self):
        if not isfinite(self.time_limit) or self.time_limit <= 0:
            raise ValueError("Exact time limit must be finite and positive")
        if any(type(v) is not int or v < 1 for v in (self.max_cells, self.max_positions, self.cache_size)):
            raise ValueError("Exact solver size and cache limits must be positive integers")


class CoverageTable(NamedTuple):
    ports: tuple[Point, ...]
    paths: tuple[tuple[CoveragePath, ...], ...]


class EndpointPlan(NamedTuple):
    length: int
    choices: tuple[tuple[int, int], ...]


def optimize_endpoints(tables: tuple[CoverageTable, ...]) -> EndpointPlan:
    """Fix the first entry, run dp[i][exit], then charge the closing connector."""
    if not tables:
        raise ValueError("At least one rectangle is required")
    best = None
    for first_entry in range(len(tables[0].ports)):
        dp = [path.length for path in tables[0].paths[first_entry]]
        parents = []
        for previous, current in zip(tables, tables[1:]):
            next_dp, layer = [], []
            for exit in range(len(current.ports)):
                cost, previous_exit, entry = min(
                    (dp[b] + distance(previous.ports[b], current.ports[a])
                     + current.paths[a][exit].length, b, a)
                    for b in range(len(previous.ports)) for a in range(len(current.ports))
                )
                next_dp.append(cost)
                layer.append((previous_exit, entry))
            parents.append(layer)
            dp = next_dp
        length, last_exit = min(
            (cost + distance(tables[-1].ports[b], tables[0].ports[first_entry]), b)
            for b, cost in enumerate(dp)
        )
        choices = [None] * len(tables)
        exit = last_exit
        for i in range(len(tables) - 1, 0, -1):
            previous_exit, entry = parents[i - 1][exit]
            choices[i] = (entry, exit)
            exit = previous_exit
        choices[0] = (first_entry, exit)
        result = EndpointPlan(length, tuple(choices))
        if best is None or (result.length, result.choices) < (best.length, best.choices):
            best = result
    return best


@dataclass(frozen=True)
class RoutingPlan:
    rectangles: tuple[Bounds, ...]
    order: tuple[int, ...]
    endpoints: tuple[tuple[Point, Point], ...]
    points: tuple[Point, ...]
    length: int

    def tour(self) -> CutterTour:
        return CutterTour(x=[x for x, _ in self.points], y=[y for _, y in self.points])


class RectangleRouter:
    """Implements #25's route/cost interface using the existing exact solver."""

    def __init__(self, *, exact: ExactConfig = ExactConfig(),
                 midpoint_policy: MidpointPolicy = "strict", order_solution_limit: int = 128,
                 plan_cache_size: int = 32, max_rectangles: int = 128):
        if midpoint_policy not in ("strict", "nearest"):
            raise ValueError("Unknown midpoint policy")
        if any(type(v) is not int or v < 1 for v in
               (order_solution_limit, plan_cache_size, max_rectangles)):
            raise ValueError("Ordering, partition and cache limits must be positive integers")
        self.exact = exact
        self.midpoint_policy = midpoint_policy
        self.order_solution_limit = order_solution_limit
        self.max_rectangles = max_rectangles
        self._coverage = lru_cache(maxsize=exact.cache_size)(self._build_coverage)
        self._plans = lru_cache(maxsize=plan_cache_size)(self._build_plan)

    def coverage_table(self, width: int, height: int, cutter: CellSet) -> CoverageTable:
        bounds = _bounds((0, 0, width, height))
        return self._coverage(width, height, _cutter_cells(cutter), _ports(bounds, self.midpoint_policy), self.exact)

    def _build_coverage(self, width, height, cells, ports, exact):
        if width * height > exact.max_cells:
            raise ExactCoverageError(f"Rectangle has {width * height} cells; limit is {exact.max_cells}")
        region = tuple((x, y) for y in range(height) for x in range(width))
        paths = [[None for _ in ports] for _ in ports]
        for a, start in enumerate(ports):
            for b in range(a, len(ports)):
                path = solve_coverage(region, cells, start=start, end=ports[b], require_optimal=True,
                                      time_limit=exact.time_limit, max_cells=exact.max_cells,
                                      max_positions=exact.max_positions)
                paths[a][b] = path
                paths[b][a] = replace(path, points=tuple(reversed(path.points)))
        return CoverageTable(ports, tuple(tuple(row) for row in paths))

    def plan(self, rectangles: Iterable[Bounds | RectangleLike], cutter: CellSet) -> RoutingPlan:
        rectangles = tuple(sorted(_bounds(r) for r in rectangles))
        if not rectangles or len(rectangles) > self.max_rectangles:
            raise ValueError(f"Partition must contain 1..{self.max_rectangles} rectangles")
        for i, a in enumerate(rectangles):
            for b in rectangles[i + 1:]:
                if max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3]):
                    raise ValueError("Partition rectangles must not overlap")
        return self._plans(rectangles, _cutter_cells(cutter), self.midpoint_policy,
                           self.order_solution_limit, self.exact)

    def _build_plan(self, rectangles, cells, policy, solution_limit, exact):
        tables = []
        for x0, y0, x1, y1 in rectangles:
            table = self._coverage(x1 - x0, y1 - y0, cells, _ports((0, 0, x1 - x0, y1 - y0), policy), exact)
            tables.append(CoverageTable(tuple((x + x0, y + y0) for x, y in table.ports), table.paths))
        order = visitation_order(tuple(table.ports for table in tables), solution_limit=solution_limit)
        ordered = tuple(tables[i] for i in order)
        endpoints = optimize_endpoints(ordered)
        points = []

        def append(segment):
            for point in segment:
                if not points or point != points[-1]:
                    points.append(point)

        for i, (table, (entry, exit)) in enumerate(zip(ordered, endpoints.choices)):
            x0, y0, _, _ = rectangles[order[i]]
            append((x + x0, y + y0) for x, y in table.paths[entry][exit].points)
            following = ordered[(i + 1) % len(ordered)]
            next_entry = endpoints.choices[(i + 1) % len(ordered)][0]
            a, b = table.ports[exit], following.ports[next_entry]
            append((a, (b[0], a[1]), b))  # Shortest axis-aligned connector.
        if len(points) > 1 and points[-1] == points[0]:
            points.pop()
        result = RoutingPlan(rectangles, order,
                             tuple((table.ports[a], table.ports[b])
                                   for table, (a, b) in zip(ordered, endpoints.choices)),
                             tuple(points), endpoints.length)
        if result.tour().length != result.length:
            raise RuntimeError("Constructed tour length differs from the cyclic DP objective")
        return result

    def route(self, rectangles: Iterable[Bounds | RectangleLike], cutter: CellSet) -> CutterTour:
        return self.plan(rectangles, cutter).tour()

    def cost(self, rectangles: Iterable[Bounds | RectangleLike], cutter: CellSet) -> int:
        return self.plan(rectangles, cutter).length

    def coverage_cache_info(self):
        return self._coverage.cache_info()

    def clear_cache(self):
        self._plans.cache_clear()
        self._coverage.cache_clear()
