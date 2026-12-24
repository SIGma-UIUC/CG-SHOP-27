"""Coalesce matching runs on consecutive scanlines."""
from collections.abc import Iterable
from itertools import groupby

from cgshop2027_pyutils.grid import CellSet

from .geometry import Partition, Point, Rectangle


def runs(xs):
    """Yield half-open intervals from a sorted, nonempty row."""
    start = previous = next(xs)
    for x in xs:
        if x != previous + 1:
            yield start, previous + 1
            start = x
        previous = x
    yield start, previous + 1


def partition(cells: CellSet, *, vertical=False) -> Partition:
    return partition_points(cells.cells(), vertical=vertical)


def partition_points(cells: Iterable[Point], *, vertical=False) -> Partition:
    """Also accept the cells of a local move without allocating a dense mask."""
    rows = sorted(cells) if vertical else sorted((y, x) for x, y in cells)
    if not rows:
        raise ValueError("Expected a nonempty region")
    rectangles = []
    last = {}
    for y, row in groupby(rows, key=lambda p: p[0]):
        for left, right in runs(x for _, x in row):
            i = last.get((left, right))
            if i is not None and rectangles[i].y1 == y:
                rectangles[i] = Rectangle(left, rectangles[i].y0, right, y + 1)
            else:
                last[left, right] = len(rectangles)
                rectangles.append(Rectangle(left, y, right, y + 1))
    if vertical:
        return tuple(sorted(r.transpose() for r in rectangles))
    return tuple(sorted(rectangles))


def validate_partition(rectangles: Partition, region: CellSet):
    """Consume each required cell exactly once, leaving the input untouched."""
    remaining = region.mask.copy()
    x, y = region.origin
    for r in rectangles:
        # Check bounds before slicing. Negative indices would wrap around.
        if not (x <= r.x0 < r.x1 <= x + region.width
                and y <= r.y0 < r.y1 <= y + region.height):
            raise ValueError("Rectangle outside the region mask")
        block = remaining[r.y0 - y:r.y1 - y, r.x0 - x:r.x1 - x]
        if not block.all():
            raise ValueError("Rectangle overlaps another rectangle or a missing cell")
        block[:] = False
    if remaining.any():
        raise ValueError("Partition leaves required cells uncovered")
