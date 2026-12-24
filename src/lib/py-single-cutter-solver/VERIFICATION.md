# Correctness of the single-cutter solver

## Claim and scope

Given nonempty official `CellSet` inputs with finite two-dimensional Boolean
masks and integer origins, a valid configuration and sufficient resources, the
solver with a conforming router returns a closed orthogonal tour covering every required cell.
It retains the minimum cost among the tours actually evaluated. This says
nothing about global optimality or the quality of a future #26 router.

Inputs and previously returned tours must remain unchanged throughout a call.
An injected router must terminate and supply a valid covering tour for every
partition. For a fixed partition and cutter the router is deterministic.
Its optional `cost` method must equal the length of the tour from `route`.
The solver checks this equality for the winner. It cannot detect a wrong
cost on a discarded candidate.
Invalid inputs or router failures may raise exceptions.

## How to check the argument

Run these commands from the solver directory.

```sh
uv run python -m unittest discover -s tests -v
uv run --with z3-solver==5.5.0.0 python tests/prove_geometry.py
```

Z3 is optional and only used for proofs. [The proof script](tests/prove_geometry.py)
checks eight mathematical lemmas over unbounded integers and Booleans. It checks
that each set of assumptions is satisfiable and the negation of each conclusion
is unsatisfiable. A timeout or unknown result fails the check.

The correspondence between these formulas and the Python loops below is a
manual argument. Python, NumPy, the official library and Z3 are trusted.
The entire Python program has not been machine-proved.

## Representation and partition invariant

Let R be the set of cells given by the true entries of the official region
mask. A true entry at row i and column j corresponds to (ox + j, oy + i).
The official iterator emits each true index once. The cutter uses the same
coordinate rule with a center-relative origin.

1. Sorting (x, y) directly for the vertical sweep is equivalent to
   swapping coordinates before a horizontal sweep. Transposition preserves
   membership and is its own inverse.
2. Consecutive distinct integers form a half-open run ending one past the
   last integer. A gap starts a new run. After processing each run, the
   rectangles cover precisely the cells processed so far, once each.
   Starting a rectangle adds that run alone. Extending an identical span
   ending at the current row adds only the new run, as checked by Z3.
   This proves the invariant by induction starting from the empty collection.
3. Splitting at an interior integer cut preserves the union and disjointness.
   A merge requires equal bounding-box and combined areas. For side-adjacent
   rectangles the missing area is the sum of each width times the omitted
   heights above and below it. These quantities are nonnegative and both
   widths are positive. Zero missing area forces all four omissions to vanish.
   Z3 checks these two facts. Transposition covers the other axis. A shift
   composes merge and split. Repartitioning applies step 2 to two disjoint
   rectangles, so chaining their cell iterators cannot introduce duplicates.
4. Validation starts with a copy of R. Before each rectangle, the remaining
   mask equals R minus all earlier rectangles. Bounds checks exclude wrapped
   or truncated slices. Every entry in the slice must still be true.
   Clearing it preserves the invariant and precludes overlap. Z3 checks the
   slice coordinates and the pointwise update. An empty remainder establishes
   exact coverage. The input mask is untouched.

## Tour validation

The supplied router determines visit order, connections and local paths.
The official `CutterTour` schema checks orthogonal edges and implicit closure.
For each required cell q, the final coverage check looks for a cutter
offset d such that q − d is among the center positions visited, including
intermediate steps and the closing edge. Z3 checks the equivalence to
q = anchor + d. A missing cell raises `ValueError`.

A router with an exact `cost` shortcut supplies the winner's tour at the end.
Otherwise the solver retains the tour produced during evaluation. The solver
checks the returned length against the winning cost in either case.

## Search invariant and termination

The cheaper evaluated start initializes the best state. At each proposal,
best cost is at most current cost. Every improvement on best also improves
current, so it must be accepted. Z3 checks that updating the incumbent then
takes the minimum of its previous cost and the trial cost. A skipped proposal
does nothing. A restart reuses an evaluated start and retains the incumbent.
Induction proves the claimed minimum, including early termination.

All scans are finite. Each iteration consumes one of a finite number of
attempts, including invalid proposals. The time limit is soft. Verification
and a route already in progress can outlast it.

## Exhaustive implementation checks

[The bounded tests](tests/test_exhaustive.py) exercise the Python functions
directly. They check both orientations of all 511 nonempty 3 × 3 masks and
every legal local replacement on that grid. Every disjoint subset of the 36
possible rectangles appears once by choosing strictly increasing indices.
For each of the 5,566 nonempty disjoint partitions, the validator accepts
the exact partition and rejects both a missing piece and a duplicate piece.

[Integration tests](tests/test_solver.py) exercise both scoring paths, error
handling and the official verifier with a saved example tour. They do not
establish the correctness or performance of any external router.
