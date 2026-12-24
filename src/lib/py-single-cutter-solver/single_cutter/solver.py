"""Public inner-loop interface and competition adapter."""
from cgshop2027_pyutils.grid import CellSet
from cgshop2027_pyutils.schemas import CGSHOP2027Instance, CGSHOP2027Solution, CutterTour
from cgshop2027_pyutils.verify import SolutionValidator

from .annealing import AnnealingConfig, anneal
from .partition import validate_partition
from .routing import RectangleRouter


def solve_single_cutter(
    region: CellSet,
    cutter: CellSet,
    *,
    router: RectangleRouter,
    config: AnnealingConfig = AnnealingConfig(),
) -> CutterTour:
    """Both arguments are cell sets. Cutter coordinates are center-relative."""
    if not region or not cutter:
        raise ValueError("Region and cutter must both be nonempty")
    best = anneal(region, cutter, router, config)
    validate_partition(best.rectangles, region)
    anchors = set(best.tour.positions())
    offsets = tuple(cutter.cells())
    for x, y in region.cells():
        if not any((x - dx, y - dy) in anchors for dx, dy in offsets):
            raise ValueError(f"Router left cell {(x, y)} uncovered")
    return best.tour


def solve(
    instance: CGSHOP2027Instance,
    *,
    router: RectangleRouter,
    config: AnnealingConfig = AnnealingConfig(),
) -> CGSHOP2027Solution:
    """Wrap a whole-region tour in the competition format, with extra cutters idle."""
    validator = SolutionValidator(instance)
    tour = solve_single_cutter(validator.region, validator.cutter, router=router, config=config)
    x, y = tour.start
    idle = [CutterTour(x=[x], y=[y]) for _ in range(instance.number_of_cutters - 1)]
    solution = CGSHOP2027Solution(instance_uid=instance.instance_uid, tours=[tour, *idle])
    errors = validator.check_for_errors(solution)
    if errors:
        raise ValueError("\n".join(errors))
    return solution
