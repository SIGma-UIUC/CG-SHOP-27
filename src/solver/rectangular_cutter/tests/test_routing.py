"""Standalone regressions for native rectangle visitation ordering."""

from itertools import permutations

import pytest

from rectangular_cutter.order import distance, visitation_order


def cycle_cost(order, costs):
    return sum(costs[a][b] for a, b in zip(order, order[1:] + order[:1]))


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


def test_native_ordering_reports_failure_instead_of_returning_an_incomplete_order(monkeypatch):
    from ortools.constraint_solver import pywrapcp

    monkeypatch.setattr(pywrapcp.RoutingModel, "SolveWithParameters", lambda *args: None)
    with pytest.raises(RuntimeError, match="could not construct"):
        visitation_order((((0, 0),), ((1, 0),)))


def test_ordering_rejects_costs_that_would_overflow_the_native_solver():
    with pytest.raises(ValueError, match="64-bit"):
        visitation_order((((0, 0),), ((2**63, 0),)))
