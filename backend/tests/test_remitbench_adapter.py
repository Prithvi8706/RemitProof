from pathlib import Path

import pytest

from app.services.ai_investigator import InvestigatorError
from app.services.pipeline import process_payment
from app.utils.loaders import Dataset
from remitbench.adapter import run_case, to_dataset
from remitbench.schema import load_case


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"


class NoProposal:
    def investigate(self, bundle):
        raise InvestigatorError("no proposal in this test")


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_dataset_holds_every_record_and_the_target_payment_first(name):
    case = load_case(EXAMPLES / f"{name}.json")
    dataset = to_dataset(case)
    assert isinstance(dataset, Dataset)
    assert dataset.payments[0] == case.payment
    assert dataset.invoices == case.invoices
    assert dataset.customers == case.customers
    assert dataset.credits == case.credits
    assert dataset.emails == case.emails


def test_related_payments_follow_the_target_payment():
    case = load_case(EXAMPLES / "EX02.json")
    earlier = case.payment.model_copy(
        update={"payment_id": "RCPT-EARLIER", "bank_reference": "IMPS-1"}
    )
    case = case.model_copy(update={"related_payments": [earlier]})
    dataset = to_dataset(case)
    assert [payment.payment_id for payment in dataset.payments] == ["RCPT-EX02", "RCPT-EARLIER"]


def test_dataset_lists_are_copies():
    case = load_case(EXAMPLES / "EX01.json")
    dataset = to_dataset(case)
    dataset.invoices.clear()
    dataset.emails.clear()
    assert len(case.invoices) == 3
    assert len(case.emails) == 1


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_no_part_of_the_gold_label_reaches_the_dataset(name):
    case = load_case(EXAMPLES / f"{name}.json")
    dataset = to_dataset(case)
    dumped = repr(dataset)
    assert not hasattr(dataset, "gold")
    assert case.gold.rationale not in dumped
    assert "review_family" not in dumped


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_run_case_is_process_payment_on_the_target_payment(name):
    case = load_case(EXAMPLES / f"{name}.json")
    result = run_case(case, NoProposal())
    direct = process_payment(case.payment.payment_id, to_dataset(case), NoProposal())
    assert result.payment["payment_id"] == case.payment.payment_id
    assert result.decision.decision in {"matched_normally", "resolved", "human_review"}
    assert result.decision.model_dump(exclude={"latency_ms"}) == direct.decision.model_dump(
        exclude={"latency_ms"}
    )
