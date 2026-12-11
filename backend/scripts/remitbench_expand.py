import argparse
import sys
from pathlib import Path
from typing import List, Optional


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from remitbench.expand import expand_tree  # noqa: E402


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Write the deterministic variants of every seed.")
    parser.add_argument("--source", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--generator-seed", type=int, required=True)
    arguments = parser.parse_args(argv)

    out = Path(arguments.out).resolve()
    if out.exists() and any(out.iterdir()):
        print(f"refusing to write into a non-empty directory: {out}")
        return 2
    read, wrote, counts = expand_tree(Path(arguments.source).resolve(), out, arguments.generator_seed)
    print(f"read {read} cases, wrote {wrote} cases to {out}")
    for operator in sorted(counts):
        print(f"{operator}: {counts[operator]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
