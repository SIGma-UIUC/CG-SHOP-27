"""Independent small-instance oracles and competition-format integration."""

from collections import deque
from dataclasses import dataclass
from itertools import permutations, product

import numpy as np
import pytest
from cgshop2027_pyutils.grid import CellSet
from cgshop2027_pyutils.schemas import CGSHOP2027Instance, CGSHOP2027Solution, CutterTour
from cgshop2027_pyutils.verify import check_for_errors

from rectangular_cutter import CoveragePath as LocalPath, ExactCoverageError
from rectangular_cutter.routing import CoverageTable, ExactConfig, RectangleRouter, optimize_endpoints
from rectangular_cutter.order import distance, visitation_order


@dataclass(frozen=True)
class Rectangle:
    """Test input matching the partitioner; production code defines no rectangle class."""
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0


def placed(rectangle, table):
    return CoverageTable(tuple((x + rectangle.x0, y + rectangle.y0) for x, y in table.ports), table.paths)


def cycle_cost(order, costs):
    return sum(costs[a][b] for a, b in zip(order, order[1:] + order[:1]))


def footprint(cells=((0, 0),)):
    x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
    mask = np.zeros((max(y for _, y in cells) - y0 + 1,
                     max(x for x, _ in cells) - x0 + 1), dtype=bool)
    for x, y in cells:
        mask[y - y0, x - x0] = True
    return CellSet(mask, (x0, y0))


@pytest.fixture(scope="module")
def local():
    return RectangleRouter(exact=ExactConfig(time_limit=10))


def independent_shortest_path(width, height, cutter, start, end):
    """BFS with unrestricted revisits; coverage is evaluated directly per cell."""
    cells = tuple(product(range(width), range(height)))
    x0 = min(-max(x for x, _ in cutter), start[0], end[0])
    x1 = max(width - 1 - min(x for x, _ in cutter), start[0], end[0])
    y0 = min(-max(y for _, y in cutter), start[1], end[1])
    y1 = max(height - 1 - min(y for _, y in cutter), start[1], end[1])

    def coverage(position):
        placed = {(position[0] + x, position[1] + y) for x, y in cutter}
        return sum(1 << i for i, cell in enumerate(cells) if cell in placed)

    initial = (start, coverage(start))
    queue, seen = deque([(initial, 0)]), {initial}
    while queue:
        (point, mask), length = queue.popleft()
        if point == end and mask == (1 << len(cells)) - 1:
            return length
        x, y = point
        for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if x0 <= neighbor[0] <= x1 and y0 <= neighbor[1] <= y1:
                state = (neighbor, mask | coverage(neighbor))
                if state not in seen:
                    seen.add(state)
                    queue.append((state, length + 1))
    raise AssertionError("Finite test grid must admit a covering path")


@pytest.mark.parametrize("width,height,cells", [
    (2, 2, ((0, 0),)),
    (2, 1, ((0, 0),)),
    (2, 2, ((0, 0), (1, 0), (0, 1))),
    (2, 2, ((-1, 0), (1, 0))),
    (2, 2, ((2, -1), (3, -1))),
])
def test_all_local_endpoint_pairs_match_exhaustive_bfs(local, width, height, cells):
    table = local.coverage_table(width, height, footprint(cells))
    for a, start in enumerate(table.ports):
        for b, end in enumerate(table.ports):
            path = table.paths[a][b]
            assert path.points[0] == start and path.points[-1] == end
            assert path.length == independent_shortest_path(width, height, cells, start, end)
            assert path.length == sum(distance(p, q) for p, q in zip(path.points, path.points[1:]))


def brute_endpoints(tables):
    return min(
        sum(table.paths[a][b].length for table, (a, b) in zip(tables, choices))
        + sum(distance(tables[i].ports[b], tables[(i + 1) % len(tables)].ports[
            choices[(i + 1) % len(tables)][0]]) for i, (_, b) in enumerate(choices))
        for choices in product(*(tuple(product(range(len(t.ports)), repeat=2)) for t in tables))
    )


@pytest.mark.parametrize("rectangles", [
    (Rectangle(0, 0, 2, 2),),
    (Rectangle(0, 0, 2, 2), Rectangle(4, -2, 6, 0)),
    (Rectangle(0, 0, 2, 2), Rectangle(4, 0, 6, 2), Rectangle(0, 4, 2, 6)),
    (Rectangle(0, 0, 2, 1), Rectangle(3, 0, 5, 2)),
])
def test_cyclic_dp_matches_brute_force(local, rectangles):
    tables = tuple(placed(r, local.coverage_table(r.width, r.height, footprint())) for r in rectangles)
    assert optimize_endpoints(tables).length == brute_endpoints(tables)


def test_closing_edge_changes_the_best_endpoint_choice():
    # Cheap open path L->R costs 2, but its return also costs 2. A closed path
    # at L costs 3, so omitting closure would select the wrong solution.
    r = Rectangle(0, 0, 2, 2)
    table = CoverageTable(((0, 0), (2, 0)), (
        (LocalPath((), 3), LocalPath((), 2)),
        (LocalPath((), 2), LocalPath((), 5)),
    ))
    result = optimize_endpoints((placed(r, table),))
    assert result.length == 3 and result.choices == ((0, 0),)


def assert_covers(rectangles, cutter, tour):
    swept = {(x + dx, y + dy) for x, y in tour.positions() for dx, dy in cutter.cells()}
    target = {(x, y) for r in rectangles for x in range(r.x0, r.x1) for y in range(r.y0, r.y1)}
    assert target <= swept


@pytest.mark.parametrize("irregular", [False, True])
def test_official_verifier_and_partition_interface(irregular):
    @dataclass(frozen=True)
    class ExternalRectangle:
        x0: int
        y0: int
        x1: int
        y1: int

    rectangles = (ExternalRectangle(-2, 3, 0, 5), ExternalRectangle(0, 3, 2, 5))
    router = RectangleRouter()
    cutter = footprint(((0, 0), (1, 0), (0, 1))) if irregular else footprint()
    tour = router.route(rectangles, cutter)
    problem = CGSHOP2027Instance.model_validate({
        "instance_uid": "two-rectangles",
        "region_to_cover": {"outer_boundary": {"x": [-2, 2, 2, -2], "y": [3, 3, 5, 5]},
                            "inner_boundaries": []},
        "cutter": ({"x": [3, 5, 5, 4, 4, 3], "y": [-2, -2, -1, -1, 0, 0]}
                   if irregular else {"x": [3, 4, 4, 3], "y": [-2, -2, -1, -1]}),
        "cutter_center": [3, -2], "number_of_cutters": 1,
    })
    solution = CGSHOP2027Solution(instance_uid=problem.instance_uid, tours=[tour])
    assert check_for_errors(problem, solution) == []
    assert_covers(rectangles, cutter, tour)
    assert router.cost(rectangles, cutter) == tour.length


@pytest.mark.parametrize("width,height,optimum", [(2, 2, 4), (2, 1, 2), (4, 1, 6), (4, 2, 8)])
def test_unit_cutter_analytic_closed_benchmarks(width, height, optimum):
    router = RectangleRouter()
    rectangle = Rectangle(0, 0, width, height)
    tour = router.route((rectangle,), footprint())
    assert tour.length == optimum
    assert_covers((rectangle,), footprint(), tour)


def test_disconnected_rectangles_and_reuse(local):
    router = local
    rectangles = (Rectangle(-4, -3, -2, -1), Rectangle(5, 3, 7, 5))
    tour = router.route(rectangles, footprint(((0, 0), (1, 0), (0, 1))))
    assert_covers(rectangles, footprint(((0, 0), (1, 0), (0, 1))), tour)
    assert all(a[0] == b[0] or a[1] == b[1] for a, b in tour.edges())
    assert tour.start != list(tour.points())[-1]
    before = local.coverage_cache_info().misses
    shifted = tuple(Rectangle(r.x0 + 10, r.y0 + 7, r.x1 + 10, r.y1 + 7) for r in rectangles)
    assert router.route(shifted, footprint(((0, 0), (1, 0), (0, 1)))).length == tour.length
    assert local.coverage_cache_info().misses == before


def test_small_global_route_matches_exhaustive_port_orders(local):
    rectangles = (Rectangle(0, 0, 2, 2), Rectangle(4, 0, 6, 2), Rectangle(0, 4, 2, 6))
    tables = tuple(placed(r, local.coverage_table(2, 2, footprint())) for r in rectangles)
    oracle = min(brute_endpoints(order) for order in permutations(tables))
    router = local
    assert router.cost(rectangles, footprint()) == oracle


def test_stationary_closed_tour_and_cache_immutability():
    router = RectangleRouter()
    rectangles = (Rectangle(0, 0, 2, 2),)
    cutter = footprint(tuple(product(range(-2, 3), repeat=2)))
    tour = router.route(rectangles, cutter)
    assert tour.length == 0 and len(list(tour.points())) == 1
    assert_covers(rectangles, cutter, tour)
    tour.x[0] = 1000
    assert router.route(rectangles, cutter).x[0] != 1000


def test_midpoint_policies_and_invalid_partitions():
    with pytest.raises(ValueError, match="odd-by-odd"):
        RectangleRouter().route((Rectangle(0, 0, 1, 1),), footprint())
    nearest = RectangleRouter(midpoint_policy="nearest")
    tour = nearest.route((Rectangle(0, 0, 1, 1),), footprint())
    assert_covers((Rectangle(0, 0, 1, 1),), footprint(), tour)
    for rectangles in ((), (Rectangle(0, 0, 2, 2), Rectangle(1, 1, 3, 3))):
        with pytest.raises(ValueError):
            nearest.route(rectangles, footprint())
    with pytest.raises(ValueError):
        nearest.route((Rectangle(0, 0, 0, 1),), footprint())
    with pytest.raises(ValueError):
        nearest.route((Rectangle(0.0, 0, 2, 2),), footprint())
    with pytest.raises(ValueError):
        nearest.route((Rectangle(0, 0, 2, 2),), CellSet(np.zeros((1, 1), dtype=bool), (0, 0)))


@pytest.mark.parametrize("width,height,ports", [
    (2, 2, ((0, 1), (2, 1), (1, 0), (1, 2))),
    (3, 2, ((0, 1), (3, 1))),
    (2, 3, ((1, 0), (1, 3))),
])
def test_selected_ports_are_exact_integer_side_midpoints(width, height, ports):
    assert RectangleRouter().coverage_table(width, height, footprint()).ports == ports


def test_supplied_orientation_is_part_of_cache_key():
    router = RectangleRouter()
    horizontal = footprint(((0, 0), (1, 0)))
    vertical = footprint(((-1, 0), (-1, 1)))
    router.coverage_table(2, 2, horizontal)
    before = router.coverage_cache_info().misses
    router.coverage_table(2, 2, vertical)
    assert router.coverage_cache_info().misses == before + 1


def test_limits_and_timeout_never_return_or_cache_approximate_paths():
    with pytest.raises(ExactCoverageError, match="cells"):
        RectangleRouter(exact=ExactConfig(max_cells=1)).coverage_table(2, 2, footprint())
    with pytest.raises(ExactCoverageError, match="positions"):
        RectangleRouter(exact=ExactConfig(max_positions=1)).coverage_table(2, 2, footprint())
    solver = RectangleRouter(exact=ExactConfig(time_limit=1e-9))
    with pytest.raises(ExactCoverageError, match="not proved"):
        solver.coverage_table(4, 4, footprint())
    assert solver.coverage_cache_info().currsize == 0


def test_lru_evicts_and_clears():
    solver = RectangleRouter(exact=ExactConfig(cache_size=1))
    solver.coverage_table(2, 1, footprint())
    solver.coverage_table(1, 2, footprint())
    before = solver.coverage_cache_info().misses
    solver.coverage_table(2, 1, footprint())
    assert solver.coverage_cache_info().misses > before
    solver.clear_cache()
    assert solver.coverage_cache_info().currsize == 0


def test_feasible_but_unproved_incumbent_is_rejected(monkeypatch):
    from ortools.sat.python import cp_model

    real_backend = cp_model.CpSolver

    class FeasibleBackend(real_backend):
        def solve(self, model, *args, **kwargs):
            assert super().solve(model, *args, **kwargs) == cp_model.OPTIMAL
            return cp_model.FEASIBLE

    monkeypatch.setattr(cp_model, "CpSolver", FeasibleBackend)
    solver = RectangleRouter()
    with pytest.raises(ExactCoverageError, match="FEASIBLE"):
        solver.coverage_table(2, 1, footprint())
    assert solver.coverage_cache_info().currsize == 0


def test_order_heuristic_preserves_cycle_and_improves_bad_order():
    points = ((0, 0), (10, 0), (0, 10), (10, 10), (4, 2), (3, 9))
    costs = tuple(tuple(distance(a, b) for b in points) for a in points)
    initial = tuple(range(len(points)))
    improved = visitation_order(tuple((p,) for p in points))
    assert improved[0] == 0 and set(improved) == set(initial)
    assert cycle_cost(improved, costs) < cycle_cost(initial, costs)
    assert visitation_order(tuple((p,) for p in points)) == visitation_order(tuple((p,) for p in points))


def test_native_routing_beats_a_known_two_opt_local_optimum():
    points = ((3, 7), (9, 1), (5, 2), (8, 8), (4, 3), (0, 7), (4, 8), (3, 0), (2, 9))
    costs = tuple(tuple(distance(a, b) for b in points) for a in points)
    order = (0, 6, 3, 1, 2, 7, 4, 5, 8)
    original = cycle_cost(order, costs)
    assert original == 42
    for i in range(1, len(order)):
        for j in range(i + 1, len(order)):
            two_opt = order[:i] + tuple(reversed(order[i:j + 1])) + order[j + 1:]
            assert cycle_cost(two_opt, costs) >= original
    improved = visitation_order(tuple((p,) for p in points))
    assert cycle_cost(improved, costs) <= 40


def test_ordering_uses_native_two_opt_and_or_opt_with_a_solution_budget(monkeypatch):
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2
    from ortools.util import optional_boolean_pb2

    parameters = pywrapcp.DefaultRoutingSearchParameters()
    monkeypatch.setattr(pywrapcp, "DefaultRoutingSearchParameters", lambda: parameters)
    ports = (((0, 0),), ((4, 0),), ((4, 4),), ((0, 4),))
    order = visitation_order(ports, solution_limit=7)
    assert set(order) == set(range(4))
    assert parameters.solution_limit == 7
    assert parameters.local_search_metaheuristic == routing_enums_pb2.LocalSearchMetaheuristic.GREEDY_DESCENT
    for field in parameters.local_search_operators.DESCRIPTOR.fields:
        expected = (optional_boolean_pb2.BOOL_TRUE if field.name in ("use_two_opt", "use_or_opt")
                    else optional_boolean_pb2.BOOL_FALSE)
        assert getattr(parameters.local_search_operators, field.name) == expected


@pytest.mark.parametrize("ports", [
    (),
    (((5, 6),),),
    (((0, 0),), ((4, 7),)),
    (((0, 0), (1, 0)),) * 3,
])
def test_ordering_keeps_every_rectangle_even_with_zero_cost_or_a_small_budget(ports):
    order = visitation_order(ports, solution_limit=1)
    assert sorted(order) == list(range(len(ports)))
    if order:
        assert order[0] == 0
    assert visitation_order(ports, solution_limit=1) == order


@pytest.mark.parametrize("ports", [
    (((0, 0),), ((6, 0),), ((6, 4),), ((0, 4),)),
    (((0, 0), (1, 0)), ((6, 0), (7, 0)), ((3, 4), (4, 4)), ((10, 7), (11, 7))),
])
def test_native_ordering_matches_exhaustive_small_tsp_instances(ports):
    costs = tuple(tuple(min(distance(a, b) for a in left for b in right)
                        for right in ports) for left in ports)
    optimum = min(cycle_cost((0, *tail), costs) for tail in permutations(range(1, len(ports))))
    assert cycle_cost(visitation_order(ports), costs) == optimum


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_order_search_rejects_invalid_solution_limits(limit):
    with pytest.raises(ValueError, match="positive integer"):
        visitation_order((((0, 0),), ((1, 0),)), solution_limit=limit)
    with pytest.raises(ValueError, match="positive integers"):
        RectangleRouter(order_solution_limit=limit)


def test_native_ordering_reports_failure_instead_of_returning_an_incomplete_order(monkeypatch):
    from ortools.constraint_solver import pywrapcp

    monkeypatch.setattr(pywrapcp.RoutingModel, "SolveWithParameters", lambda *args: None)
    with pytest.raises(RuntimeError, match="could not construct"):
        visitation_order((((0, 0),), ((1, 0),)))


def test_ordering_rejects_costs_that_would_overflow_the_native_solver():
    with pytest.raises(ValueError, match="64-bit"):
        visitation_order((((0, 0),), ((2**63, 0),)))


@pytest.mark.parametrize("bounds", [
    ((0, 0, 2, 2),),
    ((0, 0, 2, 2), (2, 0, 4, 2)),
    ((0, 0, 2, 2), (5, 4, 7, 6)),
])
def test_tuple_bounds_and_shortest_connectors(bounds):
    router = RectangleRouter()
    cutter = footprint()
    plan = router.plan(bounds, cutter)
    tour = plan.tour()
    assert_covers(tuple(Rectangle(*r) for r in bounds), cutter, tour)
    local_cost = 0
    for i, (entry, exit) in zip(plan.order, plan.endpoints):
        x0, y0, x1, y1 = plan.rectangles[i]
        table = router.coverage_table(x1 - x0, y1 - y0, cutter)
        a = table.ports.index((entry[0] - x0, entry[1] - y0))
        b = table.ports.index((exit[0] - x0, exit[1] - y0))
        local_cost += table.paths[a][b].length
    connecting = sum(distance(plan.endpoints[i][1], plan.endpoints[(i + 1) % len(bounds)][0])
                     for i in range(len(bounds)))
    assert tour.length == local_cost + connecting


def test_real_partitioner_requires_explicit_policy_for_odd_midpoints():
    from single_cutter import AnnealingConfig, solve_single_cutter

    unit = footprint()
    with pytest.raises(ValueError, match="odd-by-odd"):
        solve_single_cutter(unit, unit, router=RectangleRouter(),
                            config=AnnealingConfig(iterations=0, seconds=0))


@pytest.mark.parametrize("mask", [
    [[True]],
    [[True, True], [True, False]],
    [[True, True, True], [True, False, True], [True, True, True]],
    [[True, False, False, True]],
])
def test_real_partition_search_handles_moves_holes_and_disconnected_regions(mask):
    from single_cutter import AnnealingConfig, solve_single_cutter

    region = CellSet(np.array(mask, dtype=bool), (-5, 7))
    cutter = footprint(((-1, 0),))
    saved_region, saved_cutter = region.mask.copy(), cutter.mask.copy()
    router = RectangleRouter(midpoint_policy="nearest", exact=ExactConfig(time_limit=10))
    tour = solve_single_cutter(region, cutter, router=router,
                               config=AnnealingConfig(iterations=6, restarts=1, seed=26, seconds=None))
    assert isinstance(tour, CutterTour)
    anchors = set(tour.positions())
    assert all(any((x - dx, y - dy) in anchors for dx, dy in cutter.cells())
               for x, y in region.cells())
    np.testing.assert_array_equal(region.mask, saved_region)
    np.testing.assert_array_equal(cutter.mask, saved_cutter)


def test_real_annealing_cost_shortcut_agrees_with_route_only_after_cache_eviction():
    from types import SimpleNamespace
    from single_cutter import AnnealingConfig
    from single_cutter.annealing import anneal

    region = CellSet(np.array([[1, 1], [1, 0]], dtype=bool), (-2, 4))
    cutter = footprint()
    router = RectangleRouter(midpoint_policy="nearest", plan_cache_size=1,
                             exact=ExactConfig(time_limit=10, cache_size=1))
    config = AnnealingConfig(iterations=4, restarts=1, seed=26, seconds=None)
    scored = anneal(region, cutter, router, config)
    router.clear_cache()
    eager = anneal(region, cutter, SimpleNamespace(route=router.route), config)
    assert scored.rectangles == eager.rectangles
    assert scored.cost == eager.cost == scored.tour.length == eager.tour.length


def test_outer_loop_can_use_whole_and_assigned_regions_with_shared_router():
    from single_cutter import AnnealingConfig, solve as single_solve, solve_single_cutter

    cutter = footprint(((-1, 0),))
    whole = CellSet(np.ones((1, 4), dtype=bool), (-5, 7))
    assigned = (CellSet(np.ones((1, 2), dtype=bool), (-5, 7)),
                CellSet(np.ones((1, 2), dtype=bool), (-3, 7)))
    router = RectangleRouter(midpoint_policy="nearest", exact=ExactConfig(time_limit=10))
    config = AnnealingConfig(iterations=3, seconds=None, seed=26)
    global_tour = solve_single_cutter(whole, cutter, router=router, config=config)
    regional = [solve_single_cutter(region, cutter, router=router, config=config) for region in assigned]
    problem = CGSHOP2027Instance.model_validate({
        "instance_uid": "outer-loop-interface",
        "region_to_cover": {"outer_boundary": {"x": [-5, -1, -1, -5], "y": [7, 7, 8, 8]},
                            "inner_boundaries": []},
        "cutter": {"x": [0, 1, 1, 0], "y": [0, 0, 1, 1]},
        "cutter_center": [1, 0], "number_of_cutters": 1,
    })
    assert check_for_errors(problem, CGSHOP2027Solution(instance_uid=problem.instance_uid,
                                                      tours=[global_tour])) == []
    # #25 accepts nonempty assignments. The outer loop supplies an idle tour
    # for an empty assignment instead of asking the partitioner to route it.
    for k in (2, 3):
        x, y = regional[0].start
        tours = regional + [CutterTour(x=[x], y=[y]) for _ in range(k - len(regional))]
        solution = CGSHOP2027Solution(instance_uid=problem.instance_uid, tours=tours)
        assert len(solution.tours) == k
        assert check_for_errors(problem.model_copy(update={"number_of_cutters": k}), solution) == []
        # Exercise #25's own whole-instance adapter, which supplies idle cutters.
        case = problem.model_copy(update={"number_of_cutters": k})
        adapted = single_solve(case, router=router, config=config)
        assert len(adapted.tours) == k
        assert check_for_errors(case, adapted) == []


def test_real_partition_search_propagates_exact_solver_limits():
    from single_cutter import AnnealingConfig, solve_single_cutter

    region = CellSet(np.ones((1, 2), dtype=bool), (0, 0))
    router = RectangleRouter(midpoint_policy="nearest", exact=ExactConfig(max_cells=1))
    with pytest.raises(ExactCoverageError, match="cells"):
        solve_single_cutter(region, footprint(), router=router,
                            config=AnnealingConfig(iterations=0, seconds=0))
