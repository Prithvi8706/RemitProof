"""Named systems that map a benchmark case to a decision, and the decisions file they write."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from app.models import ProcessingResult
from app.services.ai_investigator import InvestigatorError
from app.services.pipeline import Investigator
from app.services.verifier_only import VerifierOnlyInvestigator
from remitbench.adapter import run_case
from remitbench.schema import BenchCase


ACTIONS = ("allocate", "review")
DECISION_KEYS = ("case_id", "action", "customer_id", "invoice_ids", "credit_ids", "reason")


@dataclass(frozen=True)
class SystemDecision:
    case_id: str
    action: str
    customer_id: Optional[str]
    invoice_ids: Tuple[str, ...]
    credit_ids: Tuple[str, ...]
    reason: Optional[str]


System = Callable[[BenchCase], SystemDecision]


def allocate(
    case: BenchCase, customer_id: str, invoice_ids: Sequence[str], credit_ids: Sequence[str]
) -> SystemDecision:
    return SystemDecision(
        case.case_id, "allocate", customer_id, tuple(sorted(invoice_ids)), tuple(sorted(credit_ids)), None
    )


def review(case: BenchCase, reason: str) -> SystemDecision:
    return SystemDecision(case.case_id, "review", None, (), (), reason)


def decision_from_result(case: BenchCase, result: ProcessingResult) -> SystemDecision:
    decision = result.decision
    if decision.decision in ("matched_normally", "resolved"):
        return allocate(case, decision.customer_id, decision.invoice_ids, decision.credit_ids)
    return review(case, decision.reason)


class NoModel:
    def investigate(self, bundle):
        raise InvestigatorError("this system has no model")


def rules_only(case: BenchCase) -> SystemDecision:
    result = run_case(case, NoModel())
    if result.decision.decision == "matched_normally":
        return decision_from_result(case, result)
    return review(case, result.baseline.reason)


def verifier_only(case: BenchCase) -> SystemDecision:
    return decision_from_result(case, run_case(case, VerifierOnlyInvestigator()))


def proposal_pipeline(investigator: Investigator) -> System:
    def system(case: BenchCase) -> SystemDecision:
        return decision_from_result(case, run_case(case, investigator))

    return system


MODEL_FREE_SYSTEMS: Dict[str, System] = {"rules_only": rules_only, "verifier_only": verifier_only}


def run_system(system: System, cases: Sequence[BenchCase]) -> List[SystemDecision]:
    decisions: List[SystemDecision] = []
    for case in sorted(cases, key=lambda item: item.case_id):
        decision = system(case)
        if decision.case_id != case.case_id or decision.action not in ACTIONS:
            raise ValueError(f"{case.case_id}: the system returned a malformed decision")
        decisions.append(decision)
    return decisions


def dump_decisions(decisions: Sequence[SystemDecision]) -> str:
    lines = []
    for decision in sorted(decisions, key=lambda item: item.case_id):
        record = {
            "case_id": decision.case_id,
            "action": decision.action,
            "customer_id": decision.customer_id,
            "invoice_ids": list(decision.invoice_ids),
            "credit_ids": list(decision.credit_ids),
            "reason": decision.reason,
        }
        lines.append(json.dumps(record, ensure_ascii=False) + "\n")
    return "".join(lines)


def write_decisions(path: Path, decisions: Sequence[SystemDecision]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump_decisions(decisions).encode("utf-8"))


def read_decisions(path: Path) -> Dict[str, SystemDecision]:
    decisions: Dict[str, SystemDecision] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        record = json.loads(line)
        if set(record) != set(DECISION_KEYS):
            raise ValueError(f"line {number}: unexpected keys")
        if record["action"] not in ACTIONS:
            raise ValueError(f"line {number}: unknown action")
        case_id = record["case_id"]
        if case_id in decisions:
            raise ValueError(f"line {number}: second decision for {case_id}")
        decisions[case_id] = SystemDecision(
            case_id,
            record["action"],
            record["customer_id"],
            tuple(sorted(record["invoice_ids"])),
            tuple(sorted(record["credit_ids"])),
            record["reason"],
        )
    return decisions
