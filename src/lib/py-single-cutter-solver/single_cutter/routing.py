"""Interface between the partition search and a deterministic rectangle router."""
from typing import Protocol

from cgshop2027_pyutils.grid import CellSet
from cgshop2027_pyutils.schemas import CutterTour

from .geometry import Partition


class RectangleRouter(Protocol):
    """An optional cost(rectangles, cutter) must equal route(...).length."""

    def route(self, rectangles: Partition, cutter: CellSet) -> CutterTour:
        """Cover all rectangles using cutter cells relative to the center."""
        ...


def evaluate_route(router: RectangleRouter, rectangles: Partition,
                   cutter: CellSet) -> tuple[int, CutterTour | None]:
    """Use an optional exact cost shortcut, otherwise retain the computed tour."""
    cost = getattr(router, "cost", None)
    if callable(cost):
        return cost(rectangles, cutter), None
    tour = router.route(rectangles, cutter)
    return tour.length, tour
