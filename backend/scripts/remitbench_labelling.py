import argparse
import sys
from pathlib import Path
from typing import List, Optional


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from remitbench.labelling import agreement, load_second_labels, write_blind  # noqa: E402
from remitbench.schema import load_cases  # noqa: E402


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Blind copies and agreement for the second labeller.")
    commands = parser.add_subparsers(dest="command", required=True)
    blind = commands.add_parser("blind", help="Write one blind copy per original case.")
    blind.add_argument("--cases", required=True)
    blind.add_argument("--out", required=True)
    compare = commands.add_parser("agreement", help="Compare the first labels with the filled forms.")
    compare.add_argument("--cases", required=True)
    compare.add_argument("--labels", required=True)
    arguments = parser.parse_args(argv)

    cases = load_cases(Path(arguments.cases).resolve())
    if arguments.command == "blind":
        out = Path(arguments.out).resolve()
        if out.exists() and any(out.iterdir()):
            print(f"refusing to write into a non-empty directory: {out}")
            return 2
        written = write_blind(cases, out)
        print(f"wrote {written} blind files to {out}")
        return 0

    result = agreement(cases, load_second_labels(Path(arguments.labels).resolve()))
    kappa = "undefined" if result.kappa is None else f"{result.kappa:.3f}"
    print(f"compared: {result.compared}")
    print(f"missing second label: {len(result.missing)}")
    print(f"same decision: {result.decision_agreements} of {result.compared}")
    print(f"cohen kappa (allocate or review): {kappa}")
    print(f"same allocation: {result.same_allocation} of {result.both_allocate} both-allocate")
    print(f"same review family: {result.same_family} of {result.both_review} both-review")
    for case_id in result.missing:
        print(f"missing\t{case_id}")
    for case_id in result.disagreements:
        print(f"adjudicate\t{case_id}")
    for case_id in result.family_differences:
        print(f"family\t{case_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
