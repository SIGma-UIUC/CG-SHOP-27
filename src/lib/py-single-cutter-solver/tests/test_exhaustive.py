"""Finite verification of the actual partition and move functions."""
import unittest
from itertools import combinations, product

import numpy as np
from cgshop2027_pyutils.grid import CellSet

from single_cutter import Rectangle
from single_cutter.moves import merge, repartition, shift, split
from single_cutter.partition import partition, validate_partition


def masks(size, origin):
    """Construct the expected coordinates independently of CellSet.cells()."""
    x, y = origin
    for bits in range(1, 1 << (size * size)):
        mask = np.zeros((size, size), dtype=bool)
        expected = set()
        for row, col in np.ndindex(mask.shape):
            if bits & (1 << (row * size + col)):
                mask[row, col] = True
                expected.add((x + col, y + row))
        yield CellSet(mask, origin), expected


def all_partitions(rectangles, used, start=0, pieces=()):
    # Every disjoint subset has exactly one increasing sequence of indices.
    for i in range(start, len(rectangles)):
        r = rectangles[i]
        cells = set(r.cells())
        if used.isdisjoint(cells):
            yield pieces + (r,), used | cells
            yield from all_partitions(rectangles, used | cells, i + 1, pieces + (r,))


intervals = list(combinations(range(-1, 3), 2))
GRID = sorted(Rectangle(x, y, u, v) for (x, u), (y, v) in product(intervals, repeat=2))


class ExhaustiveTests(unittest.TestCase):
    def check_partition(self, pieces, expected):
        cells = [p for r in pieces for p in r.cells()]
        self.assertEqual(set(cells), expected)
        self.assertEqual(len(cells), len(expected))

    def test_sweeps(self):
        for grid, expected in masks(3, (-1, -1)):
            for vertical in (False, True):
                self.check_partition(partition(grid, vertical=vertical), expected)

    def test_every_local_replacement(self):
        for a in GRID:
            for horizontal in (False, True):
                lo, hi = (a.y0, a.y1) if horizontal else (a.x0, a.x1)
                for cut in range(lo + 1, hi):
                    self.check_partition(split(a, cut, horizontal=horizontal), set(a.cells()))
            for b in GRID:
                if not a.adjacent(b):
                    continue
                expected = set(a.cells()) | set(b.cells())
                for vertical in (False, True):
                    self.check_partition(repartition(a, b, vertical=vertical), expected)
                box = merge(a, b)
                if box is not None:
                    self.check_partition((box,), expected)
                    lo, hi = (box.x0, box.x1) if a.x0 != b.x0 else (box.y0, box.y1)
                    for cut in range(lo + 1, hi):
                        self.check_partition(shift(a, b, cut), expected)

    def test_every_disjoint_partition(self):
        count = 0
        for pieces, required in all_partitions(GRID, set()):
            mask = np.zeros((3, 3), dtype=bool)
            for x, y in required:
                mask[y + 1, x + 1] = True
            grid = CellSet(mask, (-1, -1))
            validate_partition(pieces, grid)
            with self.assertRaises(ValueError):
                validate_partition(pieces + (pieces[0],), grid)
            with self.assertRaises(ValueError):
                validate_partition(pieces[1:], grid)
            count += 1
        self.assertEqual(count, 5566)
