# Exact coverage

This uses the CP-SAT implementation from
[PR #21](https://github.com/SIGma-UIUC/CG-SHOP-27/pull/21), from
`implementation_2` commit `ae27f419`.
Changes to the original implementation:

- `solve_coverage()` accepts entry and exit positions for open paths.
- Endpoint positions are included in the movement-grid bounds even when the
  cutter cannot cover a target cell there.
- Fixed-endpoint calls require `OPTIMAL` by default; the closed solver reports
  whether its result is proved optimal.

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
optimum. A stationary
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

## Rectangle visitation order

`rectangular_cutter.order.visitation_order()` accepts the candidate endpoint
sets of rectangles and returns a closed TSP visitation order. It uses OR-Tools
cheapest-arc initialization and native 2-opt/Or-opt improvement, with minimum
Manhattan endpoint distance as the proxy cost. The default budget is 128
accepted solutions. This stage is a heuristic; coverage and actual endpoint
selection are supplied by the rectangle-routing layer.
