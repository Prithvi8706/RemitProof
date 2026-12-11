"""Deterministic variants of a seed: renamed IDs, reordered and padded ledgers, one generated twin.

Every draw is a SHA-256 of a key string, so the same seeds and generator seed give the same bytes
on every Python version.
"""

import hashlib
import re
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Pattern, Sequence, Set, Tuple

from app.models import Invoice
from remitbench.oracle import (
    ORACLE_INVOICE_LIMIT,
    eligible_credits,
    eligible_invoices,
    minor_units,
    valid_allocations,
)
from remitbench.schema import BenchCase, Gold, Variant, load_cases, write_case
from remitbench.validate import validate_cases


RESAMPLE_COUNT = 3
DISTRACTOR_COUNT = 8
GENERATED_KINDS = ("resample", "noise")
TWIN_RATIONALE_NO_REMITTANCE = "Generated twin: every message from the customer was removed and at least two exact allocations remain."
TWIN_RATIONALE_COMPETITOR = "Generated twin: every message from the customer was removed and a competing exact allocation was added."

_DIGITS = "0123456789"
_RUN = re.compile(r"[A-Za-z0-9]+")


def draw(key: str, bound: int) -> int:
    return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big") % bound


def _token_pattern(values: Sequence[str]) -> Pattern[str]:
    ordered = sorted(set(values), key=lambda value: (-len(value), value))
    alternatives = "|".join(re.escape(value) for value in ordered)
    return re.compile(f"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])")


def _has_digit(value: str) -> bool:
    return any(character in _DIGITS for character in value)


def record_ids(case: BenchCase) -> List[str]:
    ids = [case.payment.payment_id]
    ids.extend(payment.payment_id for payment in case.related_payments)
    ids.extend(customer.customer_id for customer in case.customers)
    ids.extend(invoice.invoice_id for invoice in case.invoices)
    ids.extend(credit.credit_id for credit in case.credits)
    ids.extend(email.email_id for email in case.emails)
    return ids


def text_fields(case: BenchCase) -> List[str]:
    fields = [case.payment.remittance_reference, case.payment.bank_reference]
    for payment in case.related_payments:
        fields.extend([payment.remittance_reference, payment.bank_reference])
    fields.extend(invoice.description for invoice in case.invoices)
    fields.extend(credit.reason for credit in case.credits)
    for email in case.emails:
        fields.extend([email.subject, email.body])
    return fields


def fragments(record_id: str) -> List[str]:
    return [run for run in _RUN.findall(record_id) if len(run) >= 3 and _has_digit(run)]


def has_partial_mentions(case: BenchCase) -> bool:
    ids = record_ids(case)
    pieces = sorted({piece for record_id in ids for piece in fragments(record_id)} - set(ids))
    if not pieces:
        return False
    id_pattern = _token_pattern(ids)
    piece_pattern = _token_pattern(pieces)
    for field in text_fields(case):
        if piece_pattern.search(id_pattern.sub(" ", field)):
            return True
    return False


def rename_map(case: BenchCase, key: str) -> Dict[str, str]:
    taken = {record_id.casefold() for record_id in record_ids(case)}
    mapping: Dict[str, str] = {}
    for old in record_ids(case):
        if not _has_digit(old):
            continue
        attempt = 0
        while True:
            candidate = "".join(
                str(draw(f"{key}:{old}:{attempt}:{position}", 10)) if character in _DIGITS else character
                for position, character in enumerate(old)
            )
            if candidate.casefold() in taken:
                attempt += 1
                continue
            taken.add(candidate.casefold())
            mapping[old] = candidate
            break
    return mapping


def apply_rename(case: BenchCase, mapping: Dict[str, str]) -> dict:
    data = case.model_dump(mode="json")
    if not mapping:
        return data
    pattern = _token_pattern(list(mapping))

    def ident(record: dict, field: str) -> None:
        record[field] = mapping.get(record[field], record[field])

    def text(record: dict, field: str) -> None:
        record[field] = pattern.sub(lambda match: mapping[match.group(0)], record[field])

    for payment in [data["payment"], *data["related_payments"]]:
        ident(payment, "payment_id")
        ident(payment, "allocated_customer_id")
        text(payment, "remittance_reference")
        text(payment, "bank_reference")
    for customer in data["customers"]:
        ident(customer, "customer_id")
    for invoice in data["invoices"]:
        ident(invoice, "invoice_id")
        ident(invoice, "customer_id")
        ident(invoice, "allocated_payment_id")
        text(invoice, "description")
    for credit in data["credits"]:
        ident(credit, "credit_id")
        ident(credit, "customer_id")
        ident(credit, "invoice_id")
        ident(credit, "consumed_by_payment_id")
        text(credit, "reason")
    for email in data["emails"]:
        ident(email, "email_id")
        ident(email, "customer_id")
        text(email, "subject")
        text(email, "body")
    gold = data["gold"]
    ident(gold, "customer_id")
    gold["invoice_ids"] = [mapping.get(value, value) for value in gold["invoice_ids"]]
    gold["credit_ids"] = [mapping.get(value, value) for value in gold["credit_ids"]]
    text(gold, "rationale")
    return data


def _finish(
    data: dict, original: BenchCase, kind: str, index: int, operator: str, generator_seed: int
) -> BenchCase:
    data["case_id"] = f"{original.seed_id}.{kind}.{index}"
    data["variant"] = Variant(
        kind=kind,
        index=index,
        parent_case_id=original.case_id,
        operator=operator,
        generator_seed=generator_seed,
    ).model_dump(mode="json")
    return BenchCase.model_validate(data)


def resample(original: BenchCase, index: int, generator_seed: int) -> Optional[BenchCase]:
    if has_partial_mentions(original):
        return None
    key = f"{generator_seed}:{original.seed_id}:resample:{index}"
    data = apply_rename(original, rename_map(original, key))
    return _finish(data, original, "resample", index, "resample_ids", generator_seed)


_REORDERED = (
    ("related_payments", "payment_id"),
    ("customers", "customer_id"),
    ("invoices", "invoice_id"),
    ("credits", "credit_id"),
    ("emails", "email_id"),
)


def _reorder(data: dict, key: str) -> None:
    for name, field in _REORDERED:
        records = data[name]
        ordered = sorted(
            records,
            key=lambda record: hashlib.sha256(
                f"{key}:{name}:{record[field]}".encode("utf-8")
            ).hexdigest(),
        )
        if len(ordered) > 1 and ordered == records:
            ordered = ordered[1:] + ordered[:1]
        data[name] = ordered


def noise_reorder(original: BenchCase, generator_seed: int) -> BenchCase:
    data = original.model_dump(mode="json")
    _reorder(data, f"{generator_seed}:{original.seed_id}:noise:0")
    return _finish(data, original, "noise", 0, "noise_reorder", generator_seed)


def _target_customer(original: BenchCase) -> str:
    if original.gold.decision == "allocate" and original.gold.customer_id is not None:
        return original.gold.customer_id
    return original.invoices[0].customer_id


def _new_invoice_id(template: str, taken: Set[str], key: str) -> str:
    attempt = 0
    while True:
        if _has_digit(template):
            candidate = "".join(
                str(draw(f"{key}:{attempt}:{position}", 10)) if character in _DIGITS else character
                for position, character in enumerate(template)
            )
        else:
            candidate = f"{template}-{draw(f'{key}:{attempt}', 9000) + 1000}"
        if candidate.casefold() in taken:
            attempt += 1
            continue
        taken.add(candidate.casefold())
        return candidate


def noise_distractors(original: BenchCase, generator_seed: int) -> Optional[BenchCase]:
    key = f"{generator_seed}:{original.seed_id}:noise:1"
    customer_id = _target_customer(original)
    eligible = [invoice for invoice in eligible_invoices(original) if invoice.customer_id == customer_id]
    if len(eligible) + DISTRACTOR_COUNT > ORACLE_INVOICE_LIMIT:
        return None
    own = sorted(
        (invoice for invoice in original.invoices if invoice.customer_id == customer_id),
        key=lambda invoice: invoice.invoice_id,
    )
    taken = {record_id.casefold() for record_id in record_ids(original)}
    payment = original.payment
    floor = minor_units(payment.amount) + sum(
        minor_units(credit.amount) for credit in eligible_credits(original)
    )
    added = []
    for number in range(DISTRACTOR_COUNT):
        issue_date = payment.date - timedelta(days=1 + draw(f"{key}:date:{number}", 60))
        added.append(
            Invoice(
                invoice_id=_new_invoice_id(own[0].invoice_id, taken, f"{key}:id:{number}"),
                customer_id=customer_id,
                amount=Decimal(floor + 100 * (1 + draw(f"{key}:amount:{number}", 5000))) / 100,
                currency=payment.currency,
                issue_date=issue_date,
                due_date=issue_date + timedelta(days=30),
                description=own[draw(f"{key}:description:{number}", len(own))].description,
            )
        )
    padded = original.model_copy(update={"invoices": list(original.invoices) + added})
    if valid_allocations(padded) != valid_allocations(original):
        raise ValueError(f"{original.case_id}: distractors changed the exact allocations")
    data = padded.model_dump(mode="json")
    _reorder(data, key)
    return _finish(data, original, "noise", 1, "noise_distractors", generator_seed)


def twin_ambiguous(original: BenchCase, generator_seed: int) -> Optional[BenchCase]:
    if original.gold.decision != "allocate":
        return None
    ids = record_ids(original)
    pieces = sorted(set(ids) | {piece for record_id in ids for piece in fragments(record_id)})
    if _token_pattern(pieces).search(original.payment.bank_reference):
        return None
    key = f"{generator_seed}:{original.seed_id}:twin:0"
    payment = original.payment
    stripped = original.model_copy(
        update={"emails": [], "payment": payment.model_copy(update={"remittance_reference": ""})}
    )
    if len(valid_allocations(stripped)) >= 2:
        operator = "twin_no_remittance"
        rationale = TWIN_RATIONALE_NO_REMITTANCE
    else:
        operator = "twin_competitor"
        rationale = TWIN_RATIONALE_COMPETITOR
        target = minor_units(payment.amount)
        single = len(original.gold.invoice_ids) == 1 and not original.gold.credit_ids
        if single and target < 2:
            return None
        amounts = [target // 2, target - target // 2] if single else [target]
        own = sorted(
            (invoice for invoice in original.invoices if invoice.customer_id == original.gold.customer_id),
            key=lambda invoice: invoice.invoice_id,
        )
        taken = {record_id.casefold() for record_id in ids}
        added = []
        for number, amount in enumerate(amounts):
            added.append(
                own[0].model_copy(
                    update={
                        "invoice_id": _new_invoice_id(own[0].invoice_id, taken, f"{key}:id:{number}"),
                        "amount": Decimal(amount) / 100,
                        "status": "open",
                        "allocated_payment_id": None,
                        "issue_date": min(own[0].issue_date, payment.date),
                    }
                )
            )
        stripped = stripped.model_copy(update={"invoices": list(stripped.invoices) + added})
        if len(valid_allocations(stripped)) < 2:
            raise ValueError(
                f"{original.case_id}: the competitor did not create a second exact allocation"
            )
    data = stripped.model_dump(mode="json")
    data["gold"] = Gold(
        decision="review", review_family="ambiguous_allocation", rationale=rationale
    ).model_dump(mode="json")
    return _finish(data, original, "twin", 0, operator, generator_seed)


def expand_seed(original: BenchCase, generator_seed: int) -> List[BenchCase]:
    if original.variant.kind != "original":
        raise ValueError(f"{original.case_id}: only an original case can be expanded")
    candidates = [resample(original, index, generator_seed) for index in range(RESAMPLE_COUNT)]
    candidates.append(noise_reorder(original, generator_seed))
    candidates.append(noise_distractors(original, generator_seed))
    candidates.append(twin_ambiguous(original, generator_seed))
    return [case for case in candidates if case is not None]


def expand_tree(source: Path, destination: Path, generator_seed: int) -> Tuple[int, int, Dict[str, int]]:
    cases = load_cases(source)
    for case in cases:
        if case.variant.kind in GENERATED_KINDS or (
            case.variant.kind == "twin" and case.variant.index == 0
        ):
            raise ValueError(f"{case.case_id}: this kind and index are reserved for generated variants")
    output = list(cases)
    counts: Dict[str, int] = {}
    for case in cases:
        if case.variant.kind != "original":
            continue
        for variant in expand_seed(case, generator_seed):
            output.append(variant)
            operator = variant.variant.operator or ""
            counts[operator] = counts.get(operator, 0) + 1
    issues = validate_cases(output)
    if issues:
        first = issues[0]
        raise ValueError(
            f"expansion produced {len(issues)} validation issues; first: {first.case_id} {first.code}"
        )
    for case in sorted(output, key=lambda item: item.case_id):
        write_case(case, destination / case.seed_id / f"{case.variant.kind}.{case.variant.index}.json")
    return len(cases), len(output), dict(sorted(counts.items()))
