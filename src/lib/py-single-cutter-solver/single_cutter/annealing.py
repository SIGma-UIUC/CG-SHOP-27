"""Minimize the closed tour length of a rectangle partition."""
from dataclasses import dataclass
from math import exp, isfinite, log
from random import Random
from statistics import median
from time import monotonic

from cgshop2027_pyutils.grid import CellSet
from cgshop2027_pyutils.schemas import CutterTour

from .geometry import Partition
from .moves import propose
from .partition import partition
from .routing import RectangleRouter, evaluate_route


@dataclass(frozen=True)
class AnnealingConfig:
    iterations: int = 100
    seconds: float | None = 30.0
    seed: int = 42
    restarts: int = 0

    def __post_init__(self):
        if self.iterations < 0 or self.restarts < 0:
            raise ValueError("Iterations and restarts must be nonnegative")
        if self.seconds is not None and (not isfinite(self.seconds) or self.seconds < 0):
            raise ValueError("Expected a finite nonnegative time limit")


@dataclass(frozen=True)
class _Candidate:
    rectangles: Partition
    cost: int
    tour: CutterTour | None


@dataclass(frozen=True)
class State:
    rectangles: Partition
    tour: CutterTour
    cost: int


def accept(delta: int, temperature: float, rng: Random) -> bool:
    return delta <= 0 or rng.random() < exp(-delta / temperature)


def anneal(region: CellSet, cutter: CellSet, router: RectangleRouter,
           config: AnnealingConfig) -> State:
    best = _search(region, cutter, router, config)
    tour = best.tour if best.tour is not None else router.route(best.rectangles, cutter)
    if tour.length != best.cost:
        raise ValueError("Router cost disagrees with tour length")
    return State(best.rectangles, tour, best.cost)


def _search(region: CellSet, cutter: CellSet, router: RectangleRouter,
            config: AnnealingConfig) -> _Candidate:
    rng = Random(config.seed)
    deadline = monotonic() + config.seconds if config.seconds is not None else float("inf")

    def evaluate(rectangles):
        cost, tour = evaluate_route(router, rectangles, cutter)
        return _Candidate(rectangles, cost, tour)

    # Always evaluate one complete partition, even with a zero time budget.
    starts = [evaluate(partition(region))]
    if monotonic() < deadline:
        vertical = partition(region, vertical=True)
        if vertical != starts[0].rectangles and monotonic() < deadline:
            starts.append(evaluate(vertical))
    starts.sort(key=lambda s: s.cost)
    best = starts[0]

    # Divide the proposal budget across runs, alternating initial partitions.
    runs = min(config.restarts + 1, config.iterations)
    for run in range(runs):
        current = starts[run % len(starts)]
        count = config.iterations // runs + (run < config.iterations % runs)
        samples = min(30, count // 5)
        uphill = []
        temperature = max(1.0, current.cost * 0.01)
        for i in range(count):
            if monotonic() >= deadline:
                return best
            if i == samples and uphill:
                temperature = median(uphill) / -log(0.8)
            candidate = propose(current.rectangles, rng)
            if candidate is None:
                continue
            trial = evaluate(candidate)
            delta = trial.cost - current.cost
            if i < samples and delta > 0:
                uphill.append(delta)
            progress = max(0, i - samples) / max(1, count - samples - 1)
            if accept(delta, temperature * 0.001 ** progress, rng):
                current = trial
                if current.cost < best.cost:
                    best = current
    return best
