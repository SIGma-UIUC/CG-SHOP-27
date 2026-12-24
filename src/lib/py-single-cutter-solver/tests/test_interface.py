"""Check the public API as used by sibling solver projects."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from single_cutter import AnnealingConfig, solve_single_cutter


class InterfaceTests(unittest.TestCase):
    def test_options_must_be_named(self):
        with self.assertRaises(TypeError):
            solve_single_cutter(None, None)
        with self.assertRaises(TypeError):
            solve_single_cutter(None, None, object())
        with self.assertRaises(TypeError):
            solve_single_cutter(None, None, AnnealingConfig(), router=object())

    def test_installed_package_from_another_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            # A sibling solver may have modules with these names.
            for name in ("solver", "routing", "geometry", "partition", "annealing", "moves"):
                Path(folder, name + ".py").write_text("raise ImportError('wrong module')")
            subprocess.run(
                [sys.executable, "-E", "-c", """
from types import SimpleNamespace
import numpy as np
from cgshop2027_pyutils.schemas import CutterTour
from cgshop2027_pyutils.grid import CellSet
from single_cutter import (
    AnnealingConfig, Partition,
    Rectangle, RectangleRouter, solve, solve_single_cutter,
)

cell = CellSet(np.ones((1, 1), dtype=bool), (0, 0))
router = SimpleNamespace(route=lambda rectangles, cutter: CutterTour(x=[0], y=[0]))
tour = solve_single_cutter(cell, cell, router=router,
                           config=AnnealingConfig(iterations=0))
assert tour.length == 0
"""],
                cwd=folder,
                check=True,
            )
