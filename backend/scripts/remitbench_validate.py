import argparse
import sys
from pathlib import Path
from typing import List, Optional


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from remitbench.validate import validate_tree  # noqa: E402


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the RemitBench cases under a directory.")
    parser.add_argument("directory")
    args = parser.parse_args(argv)

    directory = Path(args.directory).resolve()
    if not directory.is_dir():
        print(f"not a directory: {directory}")
        return 2
    cases, seeds, issues = validate_tree(directory)
    for issue in issues:
        print(f"{issue.case_id}\t{issue.code}\t{issue.message}")
    print(f"checked {cases} cases in {seeds} seeds: {len(issues)} issues")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
