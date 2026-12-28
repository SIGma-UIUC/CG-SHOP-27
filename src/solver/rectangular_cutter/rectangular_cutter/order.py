"""Rectangle visitation order using OR-Tools' built-in routing search."""

from cgshop2027_pyutils.schemas import Point
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from ortools.util import optional_boolean_pb2


def distance(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def visitation_order(ports: tuple[tuple[Point, ...], ...], *,
                     solution_limit: int = 128) -> tuple[int, ...]:
    """Choose a closed TSP order; endpoint DP still determines actual connections."""
    if type(solution_limit) is not int or solution_limit < 1:
        raise ValueError("Order solution limit must be a positive integer")
    n = len(ports)
    if n < 2:
        return tuple(range(n))
    costs = [[min(distance(a, b) for a in left for b in right)
              for right in ports] for left in ports]
    if max(max(row) for row in costs) > (2**63 - 1) // n:
        raise ValueError("Rectangle travel costs exceed OR-Tools' signed 64-bit range")
    manager = pywrapcp.RoutingIndexManager(n, 1, 0)
    routing = pywrapcp.RoutingModel(manager)
    routing.SetArcCostEvaluatorOfAllVehicles(routing.RegisterTransitMatrix(costs))
    parameters = pywrapcp.DefaultRoutingSearchParameters()
    parameters.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    parameters.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GREEDY_DESCENT
    parameters.solution_limit = solution_limit
    # Delegate move generation to the library, enabling just the requested
    # neighborhoods. Avoid randomized/LNS operators and timing-based cutoffs.
    operators = parameters.local_search_operators
    for field in operators.DESCRIPTOR.fields:
        setattr(operators, field.name, optional_boolean_pb2.BOOL_FALSE)
    operators.use_two_opt = optional_boolean_pb2.BOOL_TRUE
    operators.use_or_opt = optional_boolean_pb2.BOOL_TRUE
    solution = routing.SolveWithParameters(parameters)
    if solution is None:
        raise RuntimeError(f"OR-Tools could not construct a rectangle order (status {routing.status()})")
    order = []
    index = routing.Start(0)
    while not routing.IsEnd(index):
        order.append(manager.IndexToNode(index))
        index = solution.Value(routing.NextVar(index))
    return tuple(order)
