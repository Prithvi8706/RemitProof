import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from pydantic import ValidationError

from app.utils.loaders import _validate_relationships
from remitbench.adapter import to_dataset
from remitbench.oracle import OracleLimitExceeded, valid_allocations
from remitbench.schema import BenchCase


LABEL_PRESERVING_KINDS = ("resample", "human_paraphrase", "llm_paraphrase", "noise")
PARAPHRASE_KINDS = ("human_paraphrase", "llm_paraphrase")


@dataclass(frozen=True, order=True)
class Issue:
    case_id: str
    code: str
    message: str


def _repeated(ids: Sequence[str]) -> List[str]:
    seen = set()
    repeated = set()
    for record_id in ids:
        if record_id in seen:
            repeated.add(record_id)
        seen.add(record_id)
    return sorted(repeated)


def validate_case(case: BenchCase) -> List[Issue]:
    issues: List[Issue] = []

    def add(code: str, message: str) -> None:
        issues.append(Issue(case.case_id, code, message))

    id_lists = (
        ("payment", [payment.payment_id for payment in [case.payment, *case.related_payments]]),
        ("customer", [customer.customer_id for customer in case.customers]),
        ("invoice", [invoice.invoice_id for invoice in case.invoices]),
        ("credit", [credit.credit_id for credit in case.credits]),
        ("email", [email.email_id for email in case.emails]),
    )
    for record_type, ids in id_lists:
        for record_id in _repeated(ids):
            add("V101", f"duplicate {record_type} id {record_id}")

    try:
        _validate_relationships(to_dataset(case))
    except ValueError as error:
        add("V102", str(error))

    if case.payment.status != "unmatched" or case.payment.allocated_customer_id is not None:
        add("V103", "the target payment must be unmatched and unallocated")

    gold = case.gold
    unknown_label = False
    if gold.decision == "allocate":
        customer_ids = {customer.customer_id for customer in case.customers}
        invoice_ids = {invoice.invoice_id for invoice in case.invoices}
        credit_ids = {credit.credit_id for credit in case.credits}
        if gold.customer_id not in customer_ids:
            add("V201", f"label names unknown customer {gold.customer_id}")
            unknown_label = True
        for invoice_id in sorted(set(gold.invoice_ids) - invoice_ids):
            add("V201", f"label names unknown invoice {invoice_id}")
            unknown_label = True
        for credit_id in sorted(set(gold.credit_ids) - credit_ids):
            add("V201", f"label names unknown credit {credit_id}")
            unknown_label = True

    try:
        allocations = valid_allocations(case)
    except OracleLimitExceeded as error:
        add("V204", str(error))
        return issues

    if gold.decision == "allocate" and not unknown_label:
        labelled = (gold.customer_id, tuple(sorted(gold.invoice_ids)), tuple(sorted(gold.credit_ids)))
        if labelled not in allocations:
            add("V202", "the labelled allocation is not an exact, eligible allocation of this payment")

    if gold.review_family == "ambiguous_allocation" and len(allocations) < 2:
        add(
            "V203",
            f"ambiguous_allocation needs at least 2 exact allocations; found {len(allocations)}",
        )
    if gold.review_family == "amount_mismatch" and len(allocations) >= 1:
        add("V203", f"amount_mismatch needs 0 exact allocations; found {len(allocations)}")

    return issues


def _label_shape(case: BenchCase) -> Tuple[object, ...]:
    gold = case.gold
    return (gold.decision, gold.review_family, len(gold.invoice_ids), len(gold.credit_ids))


def _without_text(case: BenchCase) -> Dict[str, object]:
    dumped = case.model_dump(mode="json", exclude={"case_id", "variant", "author_id", "gold"})
    dumped["payment"]["remittance_reference"] = ""
    for email in dumped["emails"]:
        email["subject"] = ""
        email["body"] = ""
    return dumped


def validate_seed(cases: Sequence[BenchCase]) -> List[Issue]:
    issues: List[Issue] = []
    seed_id = cases[0].seed_id
    originals = [case.case_id for case in cases if case.variant.kind == "original"]
    if originals != [f"{seed_id}.original.0"]:
        issues.append(
            Issue(
                seed_id,
                "V301",
                f"a seed needs exactly one original case with index 0; found {len(originals)}",
            )
        )
    by_id = {case.case_id: case for case in cases}
    for case in cases:
        kind = case.variant.kind
        if kind == "original":
            continue
        parent = by_id.get(case.variant.parent_case_id)
        if parent is None:
            issues.append(
                Issue(case.case_id, "V302", f"parent {case.variant.parent_case_id} is not in this seed")
            )
            continue
        if kind in LABEL_PRESERVING_KINDS and _label_shape(case) != _label_shape(parent):
            issues.append(
                Issue(
                    case.case_id,
                    "V303",
                    f"a {kind} variant must keep the decision, the review family "
                    "and the size of the allocation",
                )
            )
        if kind == "twin" and case.gold.decision == parent.gold.decision:
            issues.append(
                Issue(case.case_id, "V304", "a twin must have the opposite decision from its parent")
            )
        if kind in PARAPHRASE_KINDS and _without_text(case) != _without_text(parent):
            issues.append(
                Issue(
                    case.case_id,
                    "V305",
                    "a paraphrase may change only email subject, email body "
                    "and the payment's remittance_reference",
                )
            )
        if kind == "human_paraphrase" and case.author_id == parent.author_id:
            issues.append(
                Issue(case.case_id, "V306", "a human paraphrase must be written by a different author")
            )
    return issues


def validate_cases(cases: Sequence[BenchCase]) -> List[Issue]:
    issues: List[Issue] = []
    for case in cases:
        issues.extend(validate_case(case))
    seeds: Dict[str, List[BenchCase]] = {}
    for case in cases:
        seeds.setdefault(case.seed_id, []).append(case)
    for seed_id in sorted(seeds):
        issues.extend(validate_seed(seeds[seed_id]))
    return sorted(issues)


def validate_tree(directory: Path) -> Tuple[int, int, List[Issue]]:
    issues: List[Issue] = []
    cases: List[BenchCase] = []
    labels_by_case_id: Dict[str, str] = {}
    for path in sorted(directory.rglob("*.json")):
        label = path.relative_to(directory).as_posix()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            issues.append(Issue(label, "V001", "not valid JSON"))
            continue
        try:
            case = BenchCase.model_validate(raw)
        except ValidationError as error:
            for item in error.errors():
                location = ".".join(str(part) for part in item["loc"]) or "(case)"
                issues.append(Issue(label, "V001", f"{location}: {item['type']}"))
            continue
        if case.case_id in labels_by_case_id:
            issues.append(
                Issue(
                    label,
                    "V002",
                    f"case_id {case.case_id} is already used by {labels_by_case_id[case.case_id]}",
                )
            )
            continue
        labels_by_case_id[case.case_id] = label
        cases.append(case)
    issues.extend(validate_cases(cases))
    return len(cases), len({case.seed_id for case in cases}), sorted(issues)
