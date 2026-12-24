import unittest
from pathlib import Path
from random import Random
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from cgshop2027_pyutils.grid import CellSet, rasterize
from cgshop2027_pyutils.io import read_instance, read_solution
from cgshop2027_pyutils.schemas import CutterTour
from cgshop2027_pyutils.verify import check_for_errors

from single_cutter import (
    AnnealingConfig, Rectangle, solve, solve_single_cutter,
)
from single_cutter.annealing import accept, anneal
from single_cutter.moves import merge, propose, repartition, shift, split
from single_cutter.partition import partition, validate_partition

EXAMPLES = Path(__file__).resolve().parents[3] / "examples/test_instances1"
UNIT = CellSet(np.ones((1, 1), dtype=bool), (0, 0))
L_SHAPE = CellSet(np.array([[1, 1], [1, 0]], dtype=bool), (0, 0))


class GeometryTests(unittest.TestCase):
    def test_padded_mask_with_negative_origin(self):
        mask = np.array([[0, 0, 0, 0], [0, 1, 1, 0]], dtype=bool)
        region = CellSet(mask.copy(), (-5, 7))
        expected = (Rectangle(-4, 8, -2, 9),)
        for vertical in (False, True):
            self.assertEqual(partition(region, vertical=vertical), expected)
            validate_partition(expected, region)
        for invalid in (Rectangle(-8, 8, -6, 9), Rectangle(-5, 8, -2, 9),
                        Rectangle(-4, 8, 0, 9)):
            with self.assertRaises(ValueError):
                validate_partition((invalid,), region)
        np.testing.assert_array_equal(region.mask, mask)

    def test_all_nonempty_three_by_three_masks(self):
        rng = Random(42)
        for mask in range(1, 512):
            bits = np.array([bool(mask & (1 << i)) for i in range(9)])
            region = CellSet(bits.reshape(3, 3), (-1, -1))
            for vertical in (False, True):
                state = partition(region, vertical=vertical)
                validate_partition(state, region)
                for _ in range(5):
                    state = propose(state, rng) or state
                    validate_partition(state, region)

    def test_real_partitions(self):
        for path in EXAMPLES.glob("*.instance.json"):
            instance = read_instance(path)
            if instance.number_of_cutters == 1:
                cells = rasterize(instance.region_to_cover)
                for vertical in (False, True):
                    with self.subTest(path=path.name, vertical=vertical):
                        validate_partition(partition(cells, vertical=vertical), cells)

    def test_invalid_partitions(self):
        unit = Rectangle(0, 0, 1, 1)
        with self.assertRaises(ValueError):
            validate_partition((unit, unit), UNIT)
        with self.assertRaises(ValueError):
            validate_partition((unit,), L_SHAPE)
        with self.assertRaises(ValueError):
            partition(UNIT.difference(UNIT))
        with self.assertRaises(ValueError):
            split(unit, 0)

    def test_moves(self):
        r = Rectangle(-2, -2, 3, 3)
        for horizontal in (False, True):
            a, b = split(r, 0, horizontal=horizontal)
            self.assertEqual(merge(b, a), r)
            self.assertEqual(shift(a, b, 1), split(r, 1, horizontal=horizontal))
        a, b = partition(L_SHAPE)
        self.assertIsNone(merge(a, b))
        self.assertEqual(repartition(a, b, vertical=True), partition(L_SHAPE, vertical=True))
        self.assertFalse(Rectangle(0, 0, 1, 1).adjacent(Rectangle(1, 1, 2, 2)))


class SearchTests(unittest.TestCase):
    def test_mismatched_score(self):
        router = SimpleNamespace(
            cost=lambda pieces, cutter: 99,
            route=lambda pieces, cutter: CutterTour(x=[0], y=[0]),
        )
        with self.assertRaisesRegex(ValueError, "Router cost"):
            solve_single_cutter(UNIT, UNIT, router=router)

    def test_scoring_and_full_search_agree_across_restarts(self):
        # Both tours cover the L. Only the vertical partition gets the shorter one.
        short = CutterTour(x=[0, 1, 1, 0], y=[0, 0, 1, 1])
        long = CutterTour(x=[0, 2, 2, 0], y=[0, 0, 1, 1])
        preferred = partition(L_SHAPE, vertical=True)

        def route(pieces, cutter):
            return short if pieces == preferred else long

        config = AnnealingConfig(iterations=40, seconds=None, restarts=2)
        eager = SimpleNamespace(route=Mock(side_effect=route))
        scored = SimpleNamespace(
            route=Mock(side_effect=route),
            cost=Mock(side_effect=lambda pieces, cutter: route(pieces, cutter).length),
        )
        a = anneal(L_SHAPE, UNIT, eager, config)
        b = anneal(L_SHAPE, UNIT, scored, config)
        self.assertEqual(a, b)
        self.assertEqual(b.rectangles, preferred)
        self.assertEqual(b.tour, short)
        self.assertGreater(scored.cost.call_count, 2)
        self.assertEqual(eager.route.call_count, scored.cost.call_count)
        scored.route.assert_called_once_with(preferred, UNIT)

    def test_empty_inputs(self):
        empty = UNIT.difference(UNIT)
        router = SimpleNamespace(route=Mock())
        for region, cutter in [(empty, UNIT), (UNIT, empty)]:
            with self.assertRaises(ValueError):
                solve_single_cutter(region, cutter, router=router)
        router.route.assert_not_called()

    def test_zero_budget_and_offset_cutter(self):
        cutter = UNIT.translated(-2, 4)
        stationary = CutterTour(x=[2], y=[-4])
        router = SimpleNamespace(route=Mock(return_value=stationary))
        result = solve_single_cutter(UNIT, cutter, router=router,
                                     config=AnnealingConfig(seconds=0))
        self.assertIs(result, stationary)
        router.route.assert_called_once()
        self.assertIs(router.route.call_args.args[1], cutter)

    def test_disconnected_region_and_invalid_tour(self):
        region = UNIT | UNIT.translated(3, 0)
        complete = CutterTour(x=[0, 3], y=[0, 0])
        router = SimpleNamespace(route=Mock(return_value=complete))
        self.assertIs(solve_single_cutter(region, UNIT, router=router), complete)
        router.route.return_value = CutterTour(x=[0], y=[0])
        with self.assertRaisesRegex(ValueError, "uncovered"):
            solve_single_cutter(region, UNIT, router=router)

    def test_acceptance(self):
        self.assertTrue(accept(-1, 1, Random(0)))
        self.assertTrue(accept(0, 1, Random(0)))
        self.assertTrue(accept(1, 100, Random(0)))
        self.assertFalse(accept(1, 0.001, Random(0)))

    def test_competition_adapter_with_supplied_tour(self):
        # A known whole-region tour covers every partition of that region.
        uid = "srpg_246_821_1s3"
        instance = read_instance(EXAMPLES / f"{uid}.instance.json")
        path = EXAMPLES.parent / "test_solutions1" / f"{uid}.solution.json"
        tour = read_solution(path).tours[0]
        router = SimpleNamespace(route=Mock(return_value=tour))
        for k in (1, 3):
            case = instance.model_copy(update={"number_of_cutters": k})
            answer = solve(case, router=router, config=AnnealingConfig(iterations=0))
            self.assertEqual(check_for_errors(case, answer), [])
            self.assertEqual(answer.tours[0], tour)
            self.assertTrue(all(t.length == 0 for t in answer.tours[1:]))
