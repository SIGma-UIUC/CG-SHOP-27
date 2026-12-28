"""Regressions for PR #21's closed solver and its new fixed-endpoint mode."""

import importlib.util
from pathlib import Path
import sys

import pytest
from cgshop2027_pyutils.io import read_solution
from cgshop2027_pyutils.schemas import CGSHOP2027Instance
from cgshop2027_pyutils.verify import check_for_errors

from rectangular_cutter import ExactCoverageError, solve, solve_coverage


def instance(width=2, height=2, *, center=(0, 0), count=1):
    return CGSHOP2027Instance.model_validate({
        "instance_uid": "small",
        "region_to_cover": {"outer_boundary": {"x": [0, width, width, 0],
                                              "y": [0, 0, height, height]}, "inner_boundaries": []},
        "cutter": {"x": [0, 1, 1, 0], "y": [0, 0, 1, 1]},
        "cutter_center": center, "number_of_cutters": count,
    })


@pytest.mark.parametrize("width,height,length", [(1, 1, 0), (2, 1, 2), (2, 2, 4), (4, 1, 6)])
def test_existing_closed_solver(width, height, length):
    problem = instance(width, height)
    result = solve(problem, require_optimal=True)
    assert result.max_tour_length == length
    assert result.meta["optimal"] is True
    assert check_for_errors(problem, result) == []
    points = list(result.tours[0].points())
    assert len(points) == 1 or points[0] != points[-1]


def test_cutter_reference_center_is_preserved():
    problem = instance(1, 1, center=(1, 1))
    result = solve(problem)
    assert list(result.tours[0].points()) == [(1, 1)]
    assert check_for_errors(problem, result) == []


def test_fixed_open_endpoints_are_not_implicitly_closed():
    result = solve_coverage({(0, 0), (1, 0)}, {(0, 0)}, start=(0, 0), end=(1, 0))
    assert result.points == ((0, 0), (1, 0))
    assert result.length == 1 and result.optimal
    with pytest.raises(ValueError, match="open coverage path"):
        result.tour()


def test_endpoint_outside_covering_centers_is_included():
    cells = {(0, 0), (1, 0), (0, 1), (1, 1)}
    result = solve_coverage(cells, {(0, 0)}, start=(2, 2), end=(0, 0))
    assert result.points[0] == (2, 2) and result.points[-1] == (0, 0)
    assert result.length == 6
    assert cells <= set(result.points)


def test_equal_fixed_endpoints_still_cover_the_whole_region():
    result = solve_coverage({(0, 0), (1, 0)}, {(0, 0)}, start=(0, 0), end=(0, 0))
    assert result.length == 2
    assert result.points[0] == result.points[-1] == (0, 0)
    assert result.tour().length == result.length


@pytest.mark.parametrize("region,cutter,start,end,optimum", [
    ({(0, 0), (1, 1), (2, 2)}, {(0, 0)}, (0, 0), (2, 2), 4),
    ({(0, 0), (2, 0)}, {(0, 0)}, None, None, 4),
    ({(0, 0), (1, 0), (2, 0)}, {(0, 0), (2, 0)}, None, None, 2),
    ({(0, 0), (1, 0)}, {(2, -1), (3, -1)}, (-3, 1), (0, 1), 3),
    ({(0, 0), (0, 1), (1, 0)}, {(0, 0)}, (1, 1), (1, 1), 4),
    ({(0, 0)}, {(0, 0)}, (2, 2), (2, 2), 8),
    ({(x, y) for x in range(3) for y in range(2)}, {(0, 0)}, None, None, 6),
    ({(x, y) for x in range(3) for y in range(2)},
     {(0, 0), (1, 0), (0, 1), (1, 1)}, None, None, 2),
])
def test_sweep_bound_preserves_optima_for_sparse_regions_and_offset_cutters(
        region, cutter, start, end, optimum):
    result = solve_coverage(region, cutter, start=start, end=end)
    assert result.optimal and result.length == optimum
    assert region <= {(x + dx, y + dy) for x, y in result.points for dx, dy in cutter}
    if start is None:
        assert result.points[0] == result.points[-1]
    else:
        assert (result.points[0], result.points[-1]) == (start, end)


def test_invalid_input_does_not_silently_change_the_problem():
    with pytest.raises(ValueError, match="both"):
        solve_coverage({(0, 0)}, {(0, 0)}, start=(0, 0))
    with pytest.raises(ValueError, match="integer"):
        solve_coverage({(0, 0)}, {(0, 0)}, start=(0.5, 0), end=(1, 0))
    with pytest.raises(ValueError, match="one cutter"):
        solve(instance(count=2))


def test_legacy_closed_solver_reports_feasible_without_claiming_optimal(monkeypatch):
    from ortools.sat.python import cp_model

    class FeasibleBackend(cp_model.CpSolver):
        def solve(self, model, *args, **kwargs):
            assert super().solve(model, *args, **kwargs) == cp_model.OPTIMAL
            return cp_model.FEASIBLE

    monkeypatch.setattr(cp_model, "CpSolver", FeasibleBackend)
    result = solve(instance(2, 1))
    assert result.meta["status"] == "FEASIBLE"
    assert result.meta["optimal"] is False
    with pytest.raises(ExactCoverageError, match="not proved"):
        solve(instance(2, 1), require_optimal=True)


def test_original_file_cli_and_benchmark_directory_cli(monkeypatch, tmp_path):
    script = Path(__file__).resolve().parents[1] / "main.py"
    spec = importlib.util.spec_from_file_location("exact_cli", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / "inputs"
    source.mkdir()
    path = source / "tiny.instance.json"
    problem = instance(2, 1)
    path.write_text(problem.model_dump_json())
    output = tmp_path / "single.solution.json"
    monkeypatch.setattr(sys, "argv", ["main.py", str(path), str(output)])
    module.main()
    assert check_for_errors(problem, read_solution(output)) == []
    folder = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["main.py", str(folder), "--instances", str(source)])
    module.main()
    assert check_for_errors(problem, read_solution(folder / "tiny.solution.json")) == []
