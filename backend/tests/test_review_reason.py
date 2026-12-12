import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings

from app.models import Customer, Invoice, Payment, RemittanceEmail
from app.services.authorization import canonical_proposal
from app.services.proof_set import build_proof_set
from app.services.review_reason import (
    AUTOMATIC_RULES,
    AUTOMATIC_SINGLE,
    CASE_REASONS,
    CaseAssessment,
    assess_case,
    named_allocation_reason,
)
from app.services.search import search
from app.utils.loaders import Dataset
from tests.properties.strategies import cases
from tests.properties.test_decision_properties import LEGACY_DATASET, LEGACY_RESULTS, run


REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICES = REPO_ROOT / "backend" / "app" / "services"
ACME = Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd")
BOREALIS = Customer(
    customer_id="CUS_2",
    legal_name="Borealis Supply Ltd",
    known_payers=["Acme Trading Ltd"],
)
GENERATED = settings(
    max_examples=300,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much, HealthCheck.data_too_large],
)


def _invoice(invoice_id: str, amount: str, customer_id: str = "CUS_1", status: str = "open") -> Invoice:
    return Invoice(
        invoice_id=invoice_id,
        customer_id=customer_id,
        amount=Decimal(amount),
        currency="USD",
        issue_date=date(2026, 6, 16),
        due_date=date(2026, 7, 16),
        description="Services",
        status=status,
    )


def _payment(payment_id: str = "PAY_1", **overrides) -> Payment:
    fields = dict(
        payment_id=payment_id,
        date=date(2026, 8, 10),
        amount=Decimal("10000.00"),
        currency="USD",
        payer_name="Acme Trading Ltd",
        bank_reference="BNK-1",
    )
    fields.update(overrides)
    return Payment(**fields)


def _email(
    body: str,
    number: int = 1,
    sender: str = "ap@acmetrading.example",
    customer_id: str = "CUS_1",
) -> RemittanceEmail:
    return RemittanceEmail(
        email_id=f"EMAIL_{number}",
        sender=sender,
        customer_id=customer_id,
        date=date(2026, 8, 9),
        subject="Remittance BNK-1",
        body=body,
    )


def _dataset(invoices, emails=(), customers=(ACME,), payments=()) -> Dataset:
    return Dataset(
        payments=list(payments) or [_payment()],
        invoices=list(invoices),
        customers=list(customers),
        credits=[],
        emails=list(emails),
    )


def _key(decision: dict):
    return (
        decision["customer_id"],
        tuple(sorted(decision["invoice_ids"])),
        tuple(sorted(decision["credit_ids"])),
    )


TWO = [_invoice("INV_A", "6000.00"), _invoice("INV_B", "4000.00"), _invoice("INV_C", "10000.00")]

HAND_CASES = {
    "duplicate_bank_transaction": (
        _dataset([_invoice("INV_C", "10000.00")], payments=[_payment("PAY_1"), _payment("PAY_2")]),
        (),
    ),
    "search_incomplete": (
        _dataset([_invoice(f"INV_{index:03d}", "100.00") for index in range(65)]),
        (),
    ),
    "unread_instruction": (
        _dataset([_invoice("INV_C", "10000.00")], emails=[_email("INV_C")]),
        (),
    ),
    "payment_not_unmatched": (
        _dataset(TWO, payments=[_payment(status="matched")]),
        (),
    ),
    "no_financially_valid_allocation": (
        _dataset([_invoice("INV_A", "6000.00")]),
        (),
    ),
    "no_authorizable_allocation": (
        _dataset(TWO),
        ("multiple_financially_valid_explanations",),
    ),
    "multiple_authorizable_allocations": (
        _dataset(
            [_invoice("INV_C", "10000.00"), _invoice("INV_2C", "10000.00", customer_id="CUS_2")],
            emails=[
                _email("Apply BNK-1 only to INV_C."),
                _email(
                    "Apply BNK-1 only to INV_2C.",
                    number=2,
                    sender="ap@borealissupply.example",
                    customer_id="CUS_2",
                ),
            ],
            customers=(ACME, BOREALIS),
        ),
        (),
    ),
}


def test_the_case_reasons_are_a_closed_set():
    assert CASE_REASONS == tuple(HAND_CASES)
    assert (AUTOMATIC_RULES, AUTOMATIC_SINGLE) == ("rules_only_match", "single_authorizable_allocation")


@pytest.mark.parametrize("reason", list(HAND_CASES))
def test_each_reason_on_a_case_built_by_hand(reason):
    dataset, blocked_by = HAND_CASES[reason]
    assessment = assess_case("PAY_1", dataset)
    assert (assessment.reason, assessment.automatic, assessment.allocation) == (reason, None, None)
    assert assessment.blocked_by == blocked_by
    assert run(dataset, "PAY_1", None)["decision"]["decision"] == "human_review"


def test_the_two_automatic_outcomes_on_cases_built_by_hand():
    rules = assess_case("PAY_1", _dataset([_invoice("INV_C", "10000.00")]))
    assert rules == CaseAssessment(
        payment_id="PAY_1",
        reason=None,
        automatic="rules_only_match",
        allocation=("CUS_1", ("INV_C",), ()),
        alternative_count=1,
        authorizable_count=0,
        blocked_by=(),
    )
    single = assess_case("PAY_1", _dataset(TWO, emails=[_email("Apply BNK-1 only to INV_A and INV_B.")]))
    assert single.reason is None
    assert single.automatic == "single_authorizable_allocation"
    assert single.allocation == ("CUS_1", ("INV_A", "INV_B"), ())
    assert single.alternative_count == 2
    assert single.authorizable_count == 1
    assert single.blocked_by == ()


def test_a_refused_match_is_assessed_as_a_conflict():
    dataset = _dataset(
        [_invoice("INV_A", "6000.00"), _invoice("INV_C", "10000.00")],
        emails=[_email("Apply BNK-1 only to INV_A.")],
    )
    assessment = assess_case("PAY_1", dataset)
    assert (assessment.reason, assessment.automatic) == ("no_authorizable_allocation", None)
    assert (assessment.alternative_count, assessment.authorizable_count) == (1, 0)
    assert assessment.blocked_by == ("contradictory_evidence",)


def test_an_unknown_payment_raises_key_error():
    with pytest.raises(KeyError, match="Unknown payment: PAY_9"):
        assess_case("PAY_9", _dataset(TWO))


@pytest.mark.parametrize(
    "invoice, reference, expected",
    [
        pytest.param(_invoice("INV_A", "10000.00", status="paid"), "INV_A", "invoice_not_open", id="named_invoice_is_paid"),
        pytest.param(_invoice("INV_A", "6000.00"), "INV_A", "financial_mismatch", id="named_invoice_has_another_amount"),
        pytest.param(_invoice("INV_A", "6000.00"), "INV_Q", "unsupported_entity_relationship", id="named_invoice_is_unknown"),
        pytest.param(_invoice("INV_A", "6000.00"), "", None, id="nothing_named"),
    ],
)
def test_the_named_allocation_explains_a_case_without_an_exact_allocation(invoice, reference, expected):
    dataset = _dataset([invoice], payments=[_payment(remittance_reference=reference)])
    bundle = build_proof_set(dataset.payments[0], dataset).proof_bundle
    assert named_allocation_reason(bundle) == expected
    assessment = assess_case("PAY_1", dataset)
    assert assessment.reason == "no_financially_valid_allocation"
    assert assessment.blocked_by == ((expected,) if expected is not None else ())


def test_a_bare_identifier_in_an_email_names_no_allocation():
    dataset = _dataset([_invoice("INV_A", "6000.00")], emails=[_email("INV_A")])
    bundle = build_proof_set(dataset.payments[0], dataset).proof_bundle
    assert [email.email_id for email in bundle.candidate_emails] == ["EMAIL_1"]
    assert named_allocation_reason(bundle) is None
    assert assess_case("PAY_1", dataset).reason == "unread_instruction"


def test_legacy_assessments_agree_with_the_truth_labels_and_the_decisions():
    truth = json.loads((REPO_ROOT / "data" / "ground_truth.json").read_text(encoding="utf-8"))
    should_resolve = {row["payment_id"]: row["should_resolve"] for row in truth}
    rows = Counter()
    blocked = Counter()
    for payment_id, result in LEGACY_RESULTS.items():
        decision = result["decision"]
        assessment = assess_case(payment_id, LEGACY_DATASET)
        assert (assessment.reason is None) == should_resolve[payment_id], payment_id
        if decision["decision"] != "human_review":
            assert assessment.allocation == _key(decision), payment_id
        rows[(decision["decision"], assessment.automatic, assessment.reason)] += 1
        if assessment.reason is not None:
            blocked[assessment.blocked_by] += 1
    assert rows == {
        ("matched_normally", "rules_only_match", None): 50,
        ("resolved", "single_authorizable_allocation", None): 12,
        ("human_review", "single_authorizable_allocation", None): 6,
        ("human_review", None, "no_authorizable_allocation"): 6,
        ("human_review", None, "no_financially_valid_allocation"): 6,
    }
    assert blocked == {
        ("contradictory_evidence",): 2,
        ("multiple_financially_valid_explanations",): 2,
        ("unsupported_entity_relationship",): 2,
        ("missing_credit_note",): 2,
        ("duplicate_allocation_risk",): 1,
        ("invoice_not_open",): 1,
        ("unsupported_currency_mismatch",): 1,
        (): 1,
    }


@GENERATED
@given(cases())
def test_a_case_that_needs_review_is_never_decided_whatever_is_proposed(case):
    assessment = assess_case("PAY_1", case.dataset)
    proof_set = build_proof_set(case.dataset.payments[0], case.dataset)
    alternatives = list(search(proof_set).alternatives)
    bundle = proof_set.proof_bundle
    proposals = [None, case.proposal]
    proposals += [canonical_proposal(bundle, alternative) for alternative in alternatives[:12]]
    if assessment.allocation is not None:
        for alternative in alternatives:
            if _key(alternative.model_dump(mode="json")) == assessment.allocation:
                proposals.append(canonical_proposal(bundle, alternative))
    results = [run(case.dataset, "PAY_1", proposal) for proposal in proposals]
    decided = [result for result in results if result["decision"]["decision"] != "human_review"]
    if assessment.reason is not None:
        assert assessment.reason in CASE_REASONS
        assert decided == []
    else:
        expected = "matched_normally" if assessment.automatic == AUTOMATIC_RULES else "resolved"
        for result in decided:
            assert _key(result["decision"]) == assessment.allocation
            assert result["decision"]["decision"] == expected
        assert decided


def test_the_assessment_is_not_on_the_decision_path():
    for name in ("pipeline.py", "authorization.py", "evidence_sufficiency.py", "baseline_matcher.py"):
        assert "review_reason" not in (SERVICES / name).read_text(encoding="utf-8"), name
    module = (SERVICES / "review_reason.py").read_text(encoding="utf-8")
    assert "remitbench" not in module
    assert "load_ground_truth" not in module
