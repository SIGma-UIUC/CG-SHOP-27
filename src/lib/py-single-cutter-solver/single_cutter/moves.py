"""Each move replaces one rectangle or an adjacent pair with the same union."""
from itertools import chain
from random import Random

from .geometry import Partition, Rectangle
from .partition import partition_points


def split(r: Rectangle, cut: int, *, horizontal=False) -> Partition:
    if horizontal:
        return tuple(piece.transpose() for piece in split(r.transpose(), cut))
    return (Rectangle(r.x0, r.y0, cut, r.y1), Rectangle(cut, r.y0, r.x1, r.y1))


def merge(a: Rectangle, b: Rectangle) -> Rectangle | None:
    box = Rectangle(min(a.x0, b.x0), min(a.y0, b.y0),
                    max(a.x1, b.x1), max(a.y1, b.y1))
    return box if a.adjacent(b) and box.area == a.area + b.area else None


def shift(a: Rectangle, b: Rectangle, cut: int) -> Partition:
    box = merge(a, b)
    if box is None:
        raise ValueError("Boundary shift requires a shared full side")
    return split(box, cut, horizontal=a.y0 != b.y0)


def repartition(a: Rectangle, b: Rectangle, *, vertical: bool) -> Partition:
    return partition_points(chain(a.cells(), b.cells()), vertical=vertical)


def propose(state: Partition, rng: Random) -> Partition | None:
    a = rng.choice(state)
    neighbors = [b for b in state if a.adjacent(b)]
    moves = []
    if a.width > 1:
        moves.append(((a,), split(a, rng.randrange(a.x0 + 1, a.x1))))
    if a.height > 1:
        moves.append(((a,), split(a, rng.randrange(a.y0 + 1, a.y1), horizontal=True)))
    if neighbors:
        b = rng.choice(neighbors)
        box = merge(a, b)
        if box:
            moves.append(((a, b), (box,)))
            lo, hi = (box.x0, box.x1) if a.x0 != b.x0 else (box.y0, box.y1)
            moves.append(((a, b), shift(a, b, rng.randrange(lo + 1, hi))))
        else:
            # Sweep across the shared edge to change an L or T junction.
            moves.append(((a, b), repartition(a, b, vertical=a.y0 == b.y1 or a.y1 == b.y0)))
    moves = [(old, new) for old, new in moves if set(old) != set(new)]
    if not moves:
        return None
    old, new = rng.choice(moves)
    return tuple(sorted([r for r in state if r not in old] + list(new)))
