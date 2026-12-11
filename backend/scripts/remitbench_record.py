"""Run one system at least twice over benchmark cases and write the decisions and a manifest."""

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.ai_investigator import OllamaInvestigator  # noqa: E402
from remitbench.baselines import AbstainingModel, basic_validation, llm_abstain  # noqa: E402
from remitbench.recorder import record_run  # noqa: E402
from remitbench.schema import load_cases  # noqa: E402
from remitbench.systems import MODEL_FREE_SYSTEMS, System, proposal_pipeline  # noqa: E402


MODEL_SYSTEMS = ("proposal_pipeline", "basic_validation", "llm_abstain")
DEFAULT_HOST = "http://127.0.0.1:11434"
COMMIT_PATTERN = re.compile(r"[0-9a-f]{7,40}")
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


def build_system(name: str, model: Optional[str], model_digest: Optional[str], host: str) -> Tuple[System, dict]:
    if name in MODEL_FREE_SYSTEMS:
        return MODEL_FREE_SYSTEMS[name], {"model": None}
    if not model or not model_digest:
        raise ValueError(f"--model and --model-digest are required for {name}")
    if name == "llm_abstain":
        baseline = AbstainingModel(host, model, model_digest)
        return llm_abstain(baseline), baseline.provenance()
    investigator = OllamaInvestigator(host=host, model=model, model_digest=model_digest)
    if name == "proposal_pipeline":
        return proposal_pipeline(investigator), investigator.public_provenance()
    if name == "basic_validation":
        return basic_validation(investigator), investigator.public_provenance()
    raise ValueError(f"unknown system {name}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Record repeated runs of one system and a run manifest.")
    parser.add_argument("--cases", required=True)
    parser.add_argument("--system", required=True, choices=sorted(MODEL_FREE_SYSTEMS) + list(MODEL_SYSTEMS))
    parser.add_argument("--out", required=True)
    parser.add_argument("--code-commit", required=True)
    parser.add_argument("--recorded-on", required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--model")
    parser.add_argument("--model-digest")
    parser.add_argument("--host", default=DEFAULT_HOST)
    arguments = parser.parse_args(argv)

    if not COMMIT_PATTERN.fullmatch(arguments.code_commit):
        print("--code-commit must be 7 to 40 lowercase hex characters")
        return 2
    if not DATE_PATTERN.fullmatch(arguments.recorded_on):
        print("--recorded-on must be YYYY-MM-DD")
        return 2
    try:
        system, provenance = build_system(
            arguments.system, arguments.model, arguments.model_digest, arguments.host
        )
        cases = load_cases(Path(arguments.cases).resolve())
        manifest = record_run(
            arguments.system,
            system,
            cases,
            Path(arguments.out).resolve(),
            arguments.repeats,
            provenance,
            arguments.code_commit,
            arguments.recorded_on,
        )
    except ValueError as error:
        print(str(error))
        return 2
    answer = "yes" if manifest["deterministic"] else "no"
    print(
        f"{arguments.system}: {manifest['repeats']} runs of {manifest['case_count']} cases,"
        f" deterministic: {answer} ({manifest['differing_case_count']} differing)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
