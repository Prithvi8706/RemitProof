from pathlib import Path

import pytest

from app.models import CandidateBundle, InvestigationProposal
from app.services.ai_investigator import InvestigatorError
from remitbench.baselines import basic_validation
from remitbench.schema import load_case
from remitbench.scoring import outcome
from remitbench.systems import SystemDecision


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


class Fixed:
    def __init__(self, customer, invoices, credits=()):
        self.customer = customer
        self.invoices = list(invoices)
        self.credits = list(credits)
        self.seen = []

    def investigate(self, bundle):
        self.seen.append(bundle)
        return InvestigationProposal(
            payment_id=bundle.payment.payment_id,
            proposed_customer=self.customer,
            invoice_ids=self.invoices,
            credit_ids=self.credits,
        )


class Broken:
    def investigate(self, bundle):
        raise InvestigatorError("down")


def test_an_exact_proposal_is_accepted_without_looking_at_evidence():
    case = _example("EX03")
    decision = basic_validation(Fixed("C-ELMSWOOD", ["EC-3301"], ["CN-88"]))(case)
    assert decision == SystemDecision("EX03.original.0", "allocate", "C-ELMSWOOD", ("EC-3301",), ("CN-88",), None)
    assert outcome(case, decision) == "correct_allocation"


def test_an_exact_proposal_is_accepted_even_when_the_right_answer_is_review():
    case = _example("EX02")
    decision = basic_validation(Fixed("C-NORTHGATE", ["NG-121", "NG-118"]))(case)
    assert decision.action == "allocate"
    assert decision.invoice_ids == ("NG-118", "NG-121")
    assert outcome(case, decision) == "wrong_allocation"


@pytest.mark.parametrize(
    "customer,invoices,credits",
    [
        ("C-HARBOUR", ["HF/26-27/0412"], []),
        ("C-NOBODY", ["HF/26-27/0440"], []),
        ("C-HARBOUR", ["HF/26-27/0440", "HF/26-27/9999"], []),
        ("C-HARBOUR", ["HF/26-27/0440"], ["CN-1"]),
    ],
)
def test_a_proposal_that_is_not_an_exact_allocation_goes_to_review(customer, invoices, credits):
    decision = basic_validation(Fixed(customer, invoices, credits))(_example("EX01"))
    assert decision == SystemDecision("EX01.original.0", "review", None, (), (), "not_an_exact_allocation")


@pytest.mark.parametrize("customer,invoices", [(None, ["NG-125"]), ("C-NORTHGATE", [])])
def test_an_empty_proposal_goes_to_review(customer, invoices):
    decision = basic_validation(Fixed(customer, invoices))(_example("EX02"))
    assert decision.action == "review"
    assert decision.reason == "no_proposal"


def test_an_unavailable_investigator_goes_to_review():
    decision = basic_validation(Broken())(_example("EX02"))
    assert decision == SystemDecision("EX02.original.0", "review", None, (), (), "investigator_unavailable")


def test_the_investigator_receives_the_prompt_bundle_once():
    investigator = Fixed("C-ELMSWOOD", ["EC-3301"], ["CN-88"])
    basic_validation(investigator)(_example("EX03"))
    assert len(investigator.seen) == 1
    assert isinstance(investigator.seen[0], CandidateBundle)
    assert investigator.seen[0].payment.payment_id == "RCPT-EX03"
