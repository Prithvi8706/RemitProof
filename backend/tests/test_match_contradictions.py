from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models import BaselineResult, Customer, InvestigationProposal, Invoice, Payment, RemittanceEmail
from app.services.ai_investigator import InvestigatorError
from app.services.authorization import match_contradictions
from app.services.baseline_matcher import baseline_match
from app.services.pipeline import process_payment
from app.services.proof_set import build_proof_set
from app.services.search import search
from app.utils.loaders import Dataset, load_dataset


ACME = Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd")
BOREALIS = Customer(customer_id="CUS_2", legal_name="Borealis Supply Ltd")
UNAVAILABLE = "Investigator unavailable; no autonomous action is allowed."
CONFLICT = "conflicting_remittance_evidence"
NOT_AN_ALTERNATIVE = "matched allocation is not among the alternatives"
REPO_ROOT = Path(__file__).resolve().parents[2]


class Unavailable:
    def investigate(self, bundle) -> InvestigationProposal:
        raise InvestigatorError("unavailable")


class Fixed:
    def __init__(self, proposal: InvestigationProposal) -> None:
        self.proposal = proposal

    def investigate(self, bundle) -> InvestigationProposal:
        return self.proposal


def _invoice(invoice_id: str, amount: str, customer_id: str = "CUS_1") -> Invoice:
    return Invoice(
        invoice_id=invoice_id,
        customer_id=customer_id,
        amount=Decimal(amount),
        currency="USD",
        issue_date=date(2026, 6, 16),
        due_date=date(2026, 7, 16),
        description="Services",
    )


def _email(body: str, number: int = 1, sender: str = "ap@acmetrading.example", customer_id: str = "CUS_1") -> RemittanceEmail:
    return RemittanceEmail(
        email_id=f"EMAIL_{number}",
        sender=sender,
        customer_id=customer_id,
        date=date(2026, 8, 9),
        subject="Remittance BNK-1",
        body=body,
    )


def _dataset(emails, customers=(ACME,)) -> Dataset:
    payment = Payment(
        payment_id="PAY_1",
        date=date(2026, 8, 10),
        amount=Decimal("10000.00"),
        currency="USD",
        payer_name="Acme Trading Ltd",
        bank_reference="BNK-1",
    )
    return Dataset(
        payments=[payment],
        invoices=[_invoice("INV_A", "6000.00"), _invoice("INV_C", "10000.00")],
        customers=list(customers),
        credits=[],
        emails=list(emails),
    )


def _run(dataset: Dataset, proposal=None):
    investigator = Unavailable() if proposal is None else Fixed(proposal)
    return process_payment("PAY_1", dataset, investigator)


def _parts(dataset: Dataset):
    proof_set = build_proof_set(dataset.payments[0], dataset)
    proof_bundle = proof_set.proof_bundle
    alternatives = list(search(proof_set).alternatives)
    baseline = baseline_match(proof_bundle, alternatives=alternatives)
    return proof_bundle, alternatives, baseline


def test_no_legacy_match_has_a_contradiction():
    dataset = load_dataset(REPO_ROOT / "data")
    matched = 0
    for payment in dataset.payments:
        proof_set = build_proof_set(payment, dataset)
        proof_bundle = proof_set.proof_bundle
        alternatives = list(search(proof_set).alternatives)
        baseline = baseline_match(proof_bundle, alternatives=alternatives)
        if baseline.status != "matched":
            continue
        matched += 1
        assert match_contradictions(proof_bundle, baseline, alternatives) == [], payment.payment_id
        assert proof_bundle.candidate_emails == [], payment.payment_id
    assert matched == 50


def test_the_contradiction_names_the_email_and_both_invoice_sets():
    bundle, alternatives, baseline = _parts(_dataset([_email("Apply BNK-1 only to INV_A.")]))
    assert baseline.status == "matched"
    assert baseline.matched_invoices == ["INV_C"]
    assert match_contradictions(bundle, baseline, alternatives) == [
        "EMAIL_1 names invoices ['INV_A'] but proposal uses ['INV_C']"
    ]


@pytest.mark.parametrize(
    "body",
    ["Apply BNK-1 only to INV_C.", "Please allocate this payment to INV_C.", "Thank you for your business."],
)
def test_an_email_that_agrees_or_says_nothing_keeps_the_match(body):
    dataset = _dataset([_email(body)])
    bundle, alternatives, baseline = _parts(dataset)
    assert match_contradictions(bundle, baseline, alternatives) == []
    result = _run(dataset)
    assert result.decision.decision == "matched_normally"
    assert result.decision.invoice_ids == ["INV_C"]
    assert result.baseline.reason == "unique_deterministic_allocation"


def test_a_match_that_is_not_an_alternative_fails_closed():
    bundle, alternatives, baseline = _parts(_dataset([]))
    for update in (
        {"matched_invoices": ["INV_A"]},
        {"customer_id": "CUS_2"},
        {"matched_credits": ["CR_1"]},
    ):
        changed = baseline.model_copy(update=update)
        assert match_contradictions(bundle, changed, alternatives) == [NOT_AN_ALTERNATIVE]
    assert match_contradictions(bundle, baseline, []) == [NOT_AN_ALTERNATIVE]


def test_a_refused_match_is_reported_as_conflicting_remittance_evidence():
    result = _run(_dataset([_email("Apply BNK-1 only to INV_A.")]))
    assert result.baseline == BaselineResult(
        payment_id="PAY_1", status="unresolved", reason=CONFLICT, candidate_count=1
    )
    assert result.decision.decision == "human_review"
    assert result.decision.reason == UNAVAILABLE
    assert result.decision.customer_id is None
    assert result.decision.invoice_ids == []


@pytest.mark.parametrize(
    "invoice_ids, reason",
    [(["INV_C"], "contradictory_evidence"), (["INV_A"], "financial_mismatch")],
)
def test_after_a_refused_match_no_proposal_resolves(invoice_ids, reason):
    proposal = InvestigationProposal(
        payment_id="PAY_1",
        proposed_customer="CUS_1",
        invoice_ids=invoice_ids,
        evidence_ids=["CUS_1", "EMAIL_1"],
    )
    result = _run(_dataset([_email("Apply BNK-1 only to INV_A.")]), proposal)
    assert result.baseline.reason == CONFLICT
    assert result.decision.decision == "human_review"
    assert result.decision.reason == reason
    assert result.resolution_proof is None


def test_only_the_matched_customers_emails_count():
    dataset = _dataset(
        [_email("Apply BNK-1 only to INV_A.", sender="ap@borealissupply.example", customer_id="CUS_2")],
        customers=(ACME, BOREALIS),
    )
    bundle, alternatives, baseline = _parts(dataset)
    assert [email.email_id for email in bundle.candidate_emails] == ["EMAIL_1"]
    assert match_contradictions(bundle, baseline, alternatives) == []
    assert _run(dataset).decision.decision == "matched_normally"


def test_two_emails_one_agreeing_one_not_refuse_the_match():
    dataset = _dataset([
        _email("Apply BNK-1 only to INV_C.", number=1),
        _email("Apply BNK-1 only to INV_A.", number=2),
    ])
    bundle, alternatives, baseline = _parts(dataset)
    assert match_contradictions(bundle, baseline, alternatives) == [
        "EMAIL_2 names invoices ['INV_A'] but proposal uses ['INV_C']"
    ]
    assert _run(dataset).decision.decision == "human_review"
