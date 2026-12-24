# Single-cutter partition search

[Issue #25](https://github.com/SIGma-UIUC/CG-SHOP-27/issues/25) searches for a
short closed tour covering one region. It partitions the region into
rectangles, tries local changes by simulated annealing, and checks the
winning tour for coverage.

**This is a library. Both entry points require one deterministic router.**
The caller supplies the region and cutter. The router scores each partition
and returns a closed tour for the winner.

[Solver API for #24](#solver-api-for-24) · [Router API for #26](#router-api-for-26) ·
[Data types](#data-types) · [Algorithm and pseudocode](ALGORITHM.md) · [Verification](VERIFICATION.md)

## Installation

A Python 3.14 project in `src/solver/<project>/` can install the library
as an editable dependency with uv.

```sh
uv add --editable ../../lib/py-single-cutter-solver
```

The package imports as `single_cutter`. The public names are listed in
[`__init__.py`](single_cutter/__init__.py).

## Solver API for #24

[Multi-cutter algorithm](https://github.com/SIGma-UIUC/CG-SHOP-27/issues/24) ·
[Source](single_cutter/solver.py)

`solve_single_cutter(region, cutter, *, router, config=AnnealingConfig()) -> CutterTour`

`region` can be the whole polyomino or a nonempty assignment in global
coordinates. `cutter` is the footprint relative to its center. Both are
official `CellSet` objects. `router` and `config` are keyword-only.

Given an official `instance` and a `router`, the validator provides the
whole region and the centered cutter.

```python
from cgshop2027_pyutils.verify import SolutionValidator
from single_cutter import AnnealingConfig, solve_single_cutter

validator = SolutionValidator(instance)
tour = solve_single_cutter(
    validator.region,
    validator.cutter,
    router=router,
    config=AnnealingConfig(iterations=100, seed=42),
)
print(tour.length)
```

An assigned `CellSet` can replace `validator.region` directly.
`tour.length` includes the closing edge. `tour.positions()` yields the
starting center and every unit step through the return to the start.

**Whole-instance adapter.** `solve(instance, *, router, config=AnnealingConfig())`
returns a verified `CGSHOP2027Solution`. It assigns the entire region to
one cutter and places any remaining cutters at that tour's start. Only
`solve_single_cutter` takes a subregion.

## Router API for #26

[Rectangle routing](https://github.com/SIGma-UIUC/CG-SHOP-27/issues/26) ·
[Source](single_cutter/routing.py)

`RectangleRouter` is a Python protocol. Any object with the following
method works without inheritance. The signature uses the official
`CellSet` and `CutterTour` types and the package’s `Partition` alias.

```python
from cgshop2027_pyutils.grid import CellSet
from cgshop2027_pyutils.schemas import CutterTour
from single_cutter import Partition

def route(self, rectangles: Partition, cutter: CellSet) -> CutterTour: ...
```

- `rectangles` is the complete candidate partition. The tuple is sorted by
  coordinates for storage. The router chooses the visit order.
- `cutter` is the same center-relative footprint supplied by the caller.
- The result is one closed tour covering the union of the rectangles.
  Waypoints are integer cutter-center positions in global coordinates.
  Each edge, including the implicit return, is horizontal or vertical.
  A stationary tour has one point.

**Optional shortcut.** If the same object provides
`cost(rectangles: Partition, cutter: CellSet) -> int`, the search compares
those costs and calls `route` only for the winner. Otherwise it compares
`tour.length` and retains the winning tour. For identical inputs, the following
equality must hold.

```python
assert router.cost(rectangles, cutter) == router.route(rectangles, cutter).length
```

The solver checks this equality for the winner. It cannot check a discarded
score. The router owns any internal optimization.

## Data types

| Name | Origin | Meaning |
| --- | --- | --- |
| `CellSet` | `cgshop2027_pyutils.grid` | A Boolean mask and an integer origin. At origin `(x, y)`, `mask[row, col]` represents cell `(x + col, y + row)`. Holes and disconnected regions are supported. |
| `CutterTour` | `cgshop2027_pyutils.schemas` | Parallel `x` and `y` lists of center waypoints. The last point connects back to the first automatically. |
| `Rectangle` | `single_cutter` | Frozen dataclass with integer bounds `x0, y0, x1, y1`. Upper bounds are exclusive. Both dimensions are positive. |
| `Partition` | `single_cutter` | Alias for `tuple[Rectangle, ...]`. Rectangles are disjoint and together cover exactly the assigned cells. |
| `RectangleRouter` | `single_cutter` | Protocol for the caller-supplied `route` method. |
| `AnnealingConfig` | `single_cutter` | Frozen dataclass containing the search settings below. |

For example, the same three cells can be represented as a mask or a partition.
`CellSet.bounds` uses the last index of the bounding mask as its maximum,
whereas `Rectangle` ends one past it.

```python
import numpy as np
from cgshop2027_pyutils.grid import CellSet
from single_cutter import Partition, Rectangle

region = CellSet(np.array([[1, 1], [1, 0]], dtype=bool), (10, 5))
rectangles: Partition = (Rectangle(10, 5, 12, 6), Rectangle(10, 6, 11, 7))
assert set(region.cells()) == {cell for r in rectangles for cell in r.cells()}
```

## Search settings

| `AnnealingConfig` field | Default | Effect per call |
| --- | ---: | --- |
| `iterations` | 100 | Proposal attempts across all runs. Zero evaluates only the initial partitions. |
| `seconds` | 30.0 | Soft deadline in seconds. `None` disables it. |
| `seed` | 42 | Seed for partition proposals and acceptance decisions. |
| `restarts` | 0 | Extra runs sharing the iteration and time budgets. |

The first partition is always evaluated. A running evaluation, final route
construction and validation can extend past the deadline. Empty inputs,
an inconsistent winning cost or uncovered cells raise `ValueError`.
Exceptions from the router propagate to the caller.

## Tests

The tests run from `src/lib/py-single-cutter-solver/` without an external
router installation.

```sh
uv sync --frozen
uv run python -m unittest discover -s tests -v
```

[Verification](VERIFICATION.md) describes the checks, their limits and the
optional Z3 proof script.
