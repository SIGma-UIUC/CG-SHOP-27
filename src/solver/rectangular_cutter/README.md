# Exact coverage and rectangle routing

This uses the CP-SAT implementation from
[PR #21](https://github.com/SIGma-UIUC/CG-SHOP-27/pull/21), from
`implementation_2` commit `ae27f419`.
Changes to the original implementation:

- `solve_coverage()` accepts entry and exit positions for open paths.
- Endpoint positions are included in the movement-grid bounds even when the
  cutter cannot cover a target cell there.
- The router requires `OPTIMAL`; it never caches a feasible incumbent.

```python
from rectangular_cutter import solve_coverage

path = solve_coverage({(0, 0), (1, 0)}, {(0, 0)}, start=(0, 0), end=(1, 0))
assert path.points == ((0, 0), (1, 0))
assert path.length == 1 and path.optimal
```

Cutter cells are integer unit-square offsets relative to the cutter's center.
Nonrectangular and disconnected footprints are supported at a fixed orientation.
Motion is on the complete integer grid in the box containing all useful
covering centers and endpoints. Excursions can be clamped to that box without
removing a useful covering placement or increasing length. A spanning-tree walk
shows that at most `2*(number_of_grid_positions - 1)` moves suffice, including
for prescribed open endpoints. A feasible sweep supplies a shorter horizon
when possible and a starting solution for CP-SAT. It sweeps the region's
bounding box using one cutter cell as an anchor, trying both axes and directions.
All candidate centers remain available to the exact search.

The default guards are 64 required cells and 256 movement-grid positions.
`solve_coverage()` defaults to 50 seconds of CP-SAT search and requires an exact
optimum; the rectangle router passes its own per-pair time limit. A stationary
covering placement proves an optimum of zero without invoking CP-SAT. Exceeding
a guard or failing to establish the required status raises `ExactCoverageError`.
The model is intended for small instances and can be expensive.

Import the existing solver with `from rectangular_cutter import solve`.

```sh
uv sync --frozen
uv run --no-sync main.py input.instance.json output.solution.json
uv run --no-sync main.py output_directory --instances examples/instances
uv run --no-sync pytest -q
```

The solver's benchmark override uses its tiny bundled instances, leaving the
competition set unchanged for general solvers.

## Rectangle routing (#26)

The same project provides `RectangleRouter` for the partitioning interface in
PR #27. Pass that partitioner's rectangles directly, or use plain tuples of
exclusive bounds `(x0, y0, x1, y1)`. There is no additional rectangle class or
geometry package. Rectangles must be nonempty and interior-disjoint.

```python
import numpy as np
from cgshop2027_pyutils.grid import CellSet
from rectangular_cutter import RectangleRouter

cutter = CellSet(np.ones((1, 1), dtype=bool), (0, 0))
rectangles = ((0, 0, 2, 2), (2, 0, 4, 2))
router = RectangleRouter()
tour = router.route(rectangles, cutter)
assert router.cost(rectangles, cutter) == tour.length
print(router.plan(rectangles, cutter).endpoints)
```

The router calls `solve_coverage()` for every valid pair of side midpoints.
OR-Tools' `RoutingModel` then chooses a rectangle order using its cheapest-arc
starting route and built-in 2-opt and Or-opt operators. There is no custom
move-generation search. Cyclic dynamic programming
selects entry/exit points for that order and includes the final return segment.
Shortest L-shaped connectors may cross previously covered regions and leave
the partition; this model has no travel obstacles. Local paths and endpoint
optimization are exact, while the overall rectangle order is heuristic.

The official format requires integer center coordinates. Default `strict`
mode retains only integer side midpoints: four for even-by-even rectangles,
two when only one dimension is even, and an error for odd-by-odd rectangles.
Explicit `midpoint_policy="nearest"` instead uses the nearest integer point on
each side (lower coordinate on ties); this relaxes the geometric midpoint
restriction. The supplied `CellSet` fixes the cutter's shape, orientation, and
reference-center offset; the router does not rotate it during travel.

`ExactConfig` configures the per-pair exact solve (default 30 seconds,
64 required cells, 256 movement-grid positions) and the coverage-cache size
(default 128 tables). Only proved optimal local paths are cached. Python's
`functools.lru_cache` handles both normalized coverage tables and complete
routing plans. Translated rectangles reuse local tables. Full cutter-cell
coordinates and endpoint choices are part of the key. Use
`router.coverage_cache_info()` to inspect reuse or `router.clear_cache()` to
clear both caches. Each `route()` call returns a fresh tour. The default
partition limit is 128 rectangles. `order_solution_limit` defaults to 128
solutions accepted by the routing search, including its starting solution.
The search uses greedy descent and stops earlier at a local minimum. This
solution-count budget avoids timing-dependent order changes between `cost()`
and `route()` after cache eviction. The order remains a heuristic; only local
coverage paths and the endpoint DP have exact-optimality guarantees.

Override the search budget with `RectangleRouter(exact=ExactConfig(time_limit=60))`.
The limit applies separately to each endpoint pair and excludes model construction;
a four-port table can require ten solves. Cache hits do not repeat that work.
