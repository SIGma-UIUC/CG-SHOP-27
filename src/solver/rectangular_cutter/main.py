"""Run the existing exact solver for one file or a benchmark input directory."""

import argparse
from pathlib import Path

from cgshop2027_pyutils.io import read_instance
from rectangular_cutter import solve

EXAMPLES = Path(__file__).resolve().parent / "examples/instances"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Input instance, or benchmark output directory")
    parser.add_argument("output", type=Path, nargs="?", help="Single output solution file")
    parser.add_argument("--instances", type=Path, help="Benchmark input directory")
    parser.add_argument("--time-limit", type=float, default=50.0)
    args = parser.parse_args()
    if args.output is not None and args.instances is not None:
        parser.error("Use either input/output files or OUTPUT --instances INPUT_DIRECTORY")
    if args.output is not None:
        jobs = [(args.input, args.output)]
    else:
        source = args.instances if args.instances is not None else EXAMPLES
        paths = sorted(source.glob("*.instance.json"))
        if not paths:
            parser.error("No *.instance.json files found")
        args.input.mkdir(parents=True, exist_ok=True)
        jobs = [(path, args.input / (path.name.removesuffix(".instance.json") + ".solution.json"))
                for path in paths]
    for source, destination in jobs:
        destination.unlink(missing_ok=True)
        try:
            solution = solve(read_instance(source), time_limit=args.time_limit)
        except (ValueError, OSError, TimeoutError) as error:
            parser.exit(1, f"{error}\n")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(solution.model_dump_json(indent=2) + "\n")
        print(f"Saved {destination}; length={solution.max_tour_length}; optimal={solution.meta['optimal']}")


if __name__ == "__main__":
    main()
