# Rectangle partition search

The search changes the rectangle partition of one assigned region. Each time
it proposes a new partition, it evaluates the length of a closed tour through
all the rectangles. The objective includes travel
between rectangles and the return to the start.

For a region $P$, cutter footprint $C$ and partition $\mathcal R$, define

$$
E(\mathcal R) = \operatorname{length}(\operatorname{route}(\mathcal R,C)).
$$

The solver returns the shortest tour it evaluates. Simulated annealing is a
heuristic, so this may differ from the global optimum.

1. Score horizontal and vertical decompositions when time permits.
2. Change one rectangle or an adjacent pair without changing the required cells.
3. Accept shorter tours and ties. Sometimes accept longer tours to escape a local minimum.
4. Build and validate the best tour across all runs.

<details>
<summary>1. Starting partitions · Scanline pseudocode and a worked example</summary>

[geometry.py](single_cutter/geometry.py) represents each rectangle by its lower-left and
upper-right coordinates. Upper bounds are exclusive. For example,
`Rectangle(2, 3, 6, 5)` contains the cells with $2 \le x < 6$ and
$3 \le y < 5$. Its width is 4, its height is 2 and its area is 8. Splitting
at $x=4$ gives intervals $[2,4)$ and $[4,6)$, so the two pieces share an
edge and no cell.

[partition.py](single_cutter/partition.py) sorts occupied cells by row and then by column.
A **run** is a maximal sequence of consecutive occupied cells in one row.
A hole can split a row into multiple runs. Each run becomes the bottom of a
new rectangle unless the preceding row has a run with exactly the same
endpoints. In that case the existing rectangle grows by one row. A gap of
even one empty row prevents an extension.

```text
for each occupied row y in increasing order:
    for each run [left, right) in row y:
        r = most recent rectangle with this horizontal span
        if r exists and r ends at y:
            extend r to y + 1
        else:
            create rectangle (left, y, right, y + 1)
return the rectangles in sorted order
```

For the vertical decomposition, swap the cell coordinates, apply the same
procedure and swap the rectangle coordinates back.

```text
Region        Horizontal     Vertical
########      CCCCCCCC       AAAAACCC
########      CCCCCCCC       AAAAACCC
#####...      BBBBB...       AAAAA...
#####...      BBBBB...       AAAAA...
########      AAAAAAAA       AAAAABBB
########      AAAAAAAA       AAAAABBB
```

Each letter represents a rectangle. Both partitions contain three
rectangles and cover the same 42 cells. Their dimensions differ, so their
closed tours may have different costs even for the same cutter.

The horizontal partition is scored first. If time remains, the solver constructs
the vertical partition and scores it if it differs from the first and the
deadline has not passed. The cheaper evaluated state starts the first run.
A tie favors the horizontal state.

</details>

<details>
<summary>2. Neighboring partitions · Split, merge, shift and repartition</summary>

[moves.py](single_cutter/moves.py) picks a random rectangle A, finds every rectangle
sharing a positive-length edge with A and picks one such neighbor B if
available. Corner contact alone does not count. The solver builds a short
list of possible changes, discards changes that reproduce the same pieces
and picks uniformly from the remaining list. The four move types therefore
have different probabilities depending on the geometry. An empty list
consumes one iteration without calling the router.

#### Split

```text
Before       After
AAAAAAAA     AAABBBBB
AAAAAAAA     AAABBBBB
AAAAAAAA     AAABBBBB
```

For each axis with room for a cut, sample one interior integer coordinate.
A split produces two positive-area rectangles. Although this increases
the rectangle count, a new edge can line up with a neighbor and enable a
later merge.

#### Merge

```text
Before       After
AAABBBBB     CCCCCCCC
AAABBBBB     CCCCCCCC
AAABBBBB     CCCCCCCC
```

Let $B_{\rm box}$ be the smallest axis-aligned rectangle containing both
pieces. Since the pieces are already disjoint and adjacent, they can merge
exactly when

$$
\operatorname{area}(B_{\rm box}) =
\operatorname{area}(A) + \operatorname{area}(B).
$$

For an L-shaped pair the bounding box would fill in the missing corner,
so the merge fails this test.

#### Boundary shift

```text
Before       After
AAAAAAAA     AAAAAAAA
AAAAAAAA     AAAAAAAA
AAAAAAAA     AAAAAAAA
AAAAAAAA     BBBBBBBB
BBBBBBBB     BBBBBBBB
BBBBBBBB     BBBBBBBB
BBBBBBBB     BBBBBBBB
BBBBBBBB     BBBBBBBB
BBBBBBBB     BBBBBBBB
```

For a mergeable pair, combine the pieces and split them again parallel to
the old boundary at a random interior coordinate. If the old cut is sampled,
discard the unchanged result.

The example changes the rectangle heights from 4 and 5 to 3 and 6.
The shared edge moves while the union stays fixed.

#### Local repartition

```text
Before       After
AAAAAA       AABBBB
AAAAAA       AABBBB
BB....       AA....
BB....       AA....
BB....       AA....
```

When the pair cannot merge, sweep its union across the shared edge.
For the horizontal shared edge above, a vertical sweep changes which
rectangle contains the upper-left corner. This performs a change that
would otherwise require a split and a merge in separate iterations.

Every move replaces only the selected pieces and preserves their union.
The remaining rectangles stay unchanged. The proposal is a separate,
sorted tuple, so rejecting it leaves the current partition intact.

</details>

<details>
<summary>3. Simulated annealing · Acceptance, calibration, cooling and restarts</summary>

[annealing.py](single_cutter/annealing.py) stores the partition and its closed
tour length.
If scoring already produced a tour, the candidate retains it.
The cost difference is

$$
\Delta = E(\mathcal R_{\rm trial}) - E(\mathcal R_{\rm current}).
$$

#### Acceptance

A greedy search can get stuck if every immediate move increases the length.
For example, a split might raise the cost from 100 to 115 but enable a merge
that lowers it to 80. Simulated annealing gives the search a chance to take
that first step. At temperature $T$, the acceptance probability is

$$
P(\mathrm{accept}) =
\begin{cases}
1 & \Delta \le 0,\\
\exp(-\Delta/T) & \Delta > 0.
\end{cases}
$$

For a worsening move, draw a uniform random number in $[0,1)$ and accept
if it is below that probability. For a length increase of 10, the same
proposal becomes less likely as the search cools.

| Temperature | Probability of acceptance |
| ---: | ---: |
| 100 | 90.48% |
| 20 | 60.65% |
| 10 | 36.79% |
| 5 | 13.53% |
| 2 | 0.67% |
| 1 | 0.0045% |

#### Temperature calibration

Each run starts at the larger of 1 and 1% of its starting tour length.
For a run of $n$ iterations, the first $s = \min(30,\lfloor n/5\rfloor)$
iterations also serve as calibration. With the default 100 iterations,
this gives 20 calibration attempts. They count toward the budget and can
change the current and best states.

Record every positive cost difference during calibration, including rejected
proposals. If their median is $d$, choose the temperature that accepts a
move of that size with probability 0.8.

$$
0.8 = \exp(-d/T_0)
\quad\Longrightarrow\quad
T_0 = \frac{d}{-\ln(0.8)}.
$$

For differences 4, 6, 8, 10 and 12, the median is 8 and $T_0$ is about
35.85. If no uphill move was observed, keep the original temperature.
The 80% target is a heuristic.

#### Cooling and restarts

After calibration the solver cools geometrically with **iteration progress**.
For zero-based iteration $i$, the implementation uses

$$
p = \frac{\max(0,i-s)}{\max(1,n-s-1)}, \qquad
T(p) = T_0 \cdot 0.001^p.
$$

The first post-calibration iteration uses $T_0$. With at least two
post-calibration iterations, the last uses 0.1% of $T_0$.

| Progress | Temperature if the calibrated value is 100 |
| ---: | ---: |
| 0% | 100.00 |
| 25% | 17.78 |
| 50% | 3.16 |
| 75% | 0.56 |
| 100% | 0.10 |

Restarts share both the iteration budget and the deadline. For example,
`AnnealingConfig(iterations=1000, restarts=3)` gives four runs of 250 iterations each.
With two distinct initial states they start from the cheaper, the other,
the cheaper and the other, respectively. With only one initial state each
run starts there. Each run resets its temperature and calibration samples.
The random number generator continues its sequence and the best result
survives across runs.

</details>

<details>
<summary>4. Best tour · Example search trace and validation</summary>

`current` is the state being explored. `best` is the shortest tour evaluated
so far. The following illustrative trace shows why the solver keeps both.

| Iteration | Candidate length | Accepted? | Current | Best |
| ---: | ---: | --- | ---: | ---: |
| 0 | — | Initial state | 100 | 100 |
| 1 | 95 | Yes | 95 | 95 |
| 2 | 102 | Yes | 102 | 95 |
| 3 | 98 | Yes | 98 | 95 |
| 4 | 90 | Yes | 90 | 90 |
| 5 | 110 | No | 90 | 90 |
| 6 | 85 | Yes | 85 | 85 |
| 7 | 88 | Yes | 88 | 85 |

The solver returns the tour of length 85. Accepting the last move lets the
search explore a different partition without losing that result.

[solver.py](single_cutter/solver.py) checks the winning partition and tour before returning.

1. **Exact region.** The union of rectangle cells must equal $P$. This
   detects gaps, filled holes and cells added outside the region.
2. **No overlaps.** On a copy of the region mask, check that each rectangle
   lies within bounds and contains only required, unvisited cells. Clear its
   slice. Any cells left at the end indicate a gap.
3. **Coverage.** Let $A$ contain every center position along the tour,
   including intermediate unit steps and the closing edge. The swept cells
   are the Minkowski sum $A \oplus C = \{a+c \mid a \in A,\ c \in C\}$.
   For each region cell $q$, the implementation looks for a cutter offset
   $c$ such that $q-c \in A$. This verifies $P \subseteq A \oplus C$.
   The cutter may sweep outside the region.
4. **Competition output.** The optional `solve` adapter checks the whole
   solution with the official `SolutionValidator`, including the tour count.

</details>

<details>
<summary>Complete search pseudocode</summary>

Here `evaluate` records the closed cost and any tour already constructed.
`starts` contains only the initial states that were actually evaluated.

```text
solve_single_cutter(region, cutter, *, router, config):
    seed the random generator and start the shared deadline
    evaluate(rectangles):
        if router supplies cost:
            return (rectangles, router.cost(rectangles, cutter), no tour)
        tour = router.route(rectangles, cutter)
        return (rectangles, tour.length, tour)

    starts = [evaluate(horizontal_partition(region))]
    if time remains:
        vertical = vertical_partition(region)
        if vertical differs from the first partition and time remains:
            append evaluate(vertical) to starts
    sort starts by increasing tour length
    best = starts[0]

    runs = min(config.restarts + 1, config.iterations)
    if runs > 0, divide attempts evenly, giving extras to earlier runs
    for each run j with n iterations (skip if runs is zero):
        current = starts[j modulo length(starts)]
        T0 = max(1, 0.01 * current.cost)
        s = min(30, floor(n / 5))
        uphill = []

        for i from 0 through n - 1:
            if deadline reached:
                exit both loops
            if i == s and uphill is nonempty:
                T0 = median(uphill) / -ln(0.8)

            proposal = propose(current.rectangles)
            if proposal is empty:
                continue
            trial = evaluate(proposal)
            delta = trial.cost - current.cost
            if i < s and delta > 0:
                append delta to uphill

            p = max(0, i - s) / max(1, n - s - 1)
            T = T0 * 0.001^p
            if delta <= 0 or uniform_random() < exp(-delta / T):
                current = trial
                if current.cost < best.cost:
                    best = current

    if best.tour is absent:
        best.tour = router.route(best.rectangles, cutter)
    require best.tour.length == best.cost
    validate_partition(best.rectangles, region)
    validate_coverage(best.tour, region, cutter)
    return best.tour
```

</details>
