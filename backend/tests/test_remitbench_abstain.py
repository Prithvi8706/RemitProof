import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from remitbench.baselines import (
    GENERATION_OPTIONS,
    PROMPT_PATH,
    AbstainingAnswer,
    AbstainingModel,
    llm_abstain,
)
from remitbench.labelling import INPUT_FIELDS
from remitbench.schema import load_case
from remitbench.scoring import outcome
from remitbench.systems import SystemDecision


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
PROMPT_SHA256 = "794f62a662fa4bac2370f9fc72315241f56d80ea55b08c40102e8274f2644c7f"
PROVENANCE_KEYS = [
    "baseline_version",
    "model",
    "model_digest",
    "host_sha256",
    "generation_options",
    "prompt_sha256",
    "answer_schema_sha256",
]


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


class Recorder:
    def __init__(self, content=None, error=None, raw=None):
        self.content = content
        self.error = error
        self.raw = raw
        self.calls = []

    def __call__(self, url, payload, timeout_seconds):
        self.calls.append((url, payload, timeout_seconds))
        if self.error is not None:
            raise self.error
        if self.raw is not None:
            return self.raw
        return {"message": {"content": json.dumps(self.content)}}


def _model(transport):
    return AbstainingModel(
        "http://user:secret@model.example:11434/",
        "some-model",
        "sha256:abc",
        timeout_seconds=7,
        transport=transport,
    )


def _prompt_text():
    return PROMPT_PATH.read_text(encoding="utf-8")


def test_prompt_is_pinned_and_contains_no_example_identifier_or_json():
    assert PROMPT_PATH.name == "abstaining_baseline.txt"
    text = _prompt_text()
    normalized = text.replace("\r\n", "\n")
    assert hashlib.sha256(normalized.encode("utf-8")).hexdigest() == PROMPT_SHA256
    for forbidden in ("EXAMPLE", "INV_", "CUS_", "PAY_", "{", "}"):
        assert forbidden not in text
    assert "Abstaining is a normal and correct answer." in text


def test_answer_schema():
    assert AbstainingAnswer(decision="abstain").invoice_ids == []
    assert AbstainingAnswer(decision="allocate", customer_id="C-1", invoice_ids=["A"]).credit_ids == []
    with pytest.raises(ValidationError):
        AbstainingAnswer(decision="allocate")
    with pytest.raises(ValidationError):
        AbstainingAnswer(decision="allocate", customer_id="C-1")
    with pytest.raises(ValidationError):
        AbstainingAnswer(decision="resolve")
    with pytest.raises(ValidationError):
        AbstainingAnswer.model_validate({"decision": "abstain", "confidence": 0.9})


def test_request_carries_the_records_and_nothing_of_the_label():
    case = _example("EX01")
    recorder = Recorder({"decision": "abstain", "reason": "unclear"})
    _model(recorder).answer(case)
    assert len(recorder.calls) == 1
    url, payload, timeout_seconds = recorder.calls[0]
    assert url == "http://user:secret@model.example:11434/api/chat"
    assert timeout_seconds == 7
    assert list(payload) == ["model", "messages", "stream", "format", "options"]
    assert payload["model"] == "some-model"
    assert payload["stream"] is False
    assert payload["options"] == GENERATION_OPTIONS == {"temperature": 0, "seed": 0}
    assert payload["format"] == AbstainingAnswer.model_json_schema()
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]
    assert payload["messages"][0]["content"] == _prompt_text()
    user_content = payload["messages"][1]["content"]
    records = json.loads(user_content)
    assert list(records) == list(INPUT_FIELDS)
    assert records["emails"] == case.model_dump(mode="json")["emails"]
    assert case.gold.rationale not in user_content
    assert "gold" not in user_content
    assert "author_id" not in user_content


def test_allocate_and_abstain_answers_become_decisions():
    case = _example("EX01")
    allocating = Recorder(
        {"decision": "allocate", "customer_id": "C-HARBOUR", "invoice_ids": ["HF/26-27/0431", "HF/26-27/0412"]}
    )
    decision = llm_abstain(_model(allocating))(case)
    assert decision == SystemDecision(
        "EX01.original.0", "allocate", "C-HARBOUR", ("HF/26-27/0412", "HF/26-27/0431"), (), None
    )
    assert outcome(case, decision) == "correct_allocation"
    abstaining = Recorder({"decision": "abstain", "reason": "unclear"})
    assert llm_abstain(_model(abstaining))(case) == SystemDecision(
        "EX01.original.0", "review", None, (), (), "model_abstained"
    )


def test_the_answer_is_not_checked_against_the_ledger():
    case = _example("EX02")
    recorder = Recorder({"decision": "allocate", "customer_id": "C-NOBODY", "invoice_ids": ["NOT-IN-LEDGER"]})
    decision = llm_abstain(_model(recorder))(case)
    assert decision.action == "allocate"
    assert decision.invoice_ids == ("NOT-IN-LEDGER",)
    assert outcome(case, decision) == "wrong_allocation"


@pytest.mark.parametrize(
    "recorder",
    [
        Recorder(error=OSError("connection refused")),
        Recorder(raw={"error": "model not found"}),
        Recorder(raw={"message": {"content": "not json"}}),
        Recorder({"decision": "allocate"}),
        Recorder(raw={"message": None}),
    ],
    ids=["network", "no-message", "not-json", "invalid-answer", "null-message"],
)
def test_a_failed_or_malformed_reply_goes_to_review(recorder):
    recorder.calls = []
    decision = llm_abstain(_model(recorder))(_example("EX01"))
    assert decision == SystemDecision("EX01.original.0", "review", None, (), (), "model_unavailable")
    assert len(recorder.calls) == 1


def test_provenance_names_the_model_and_hides_the_host():
    record = _model(Recorder()).provenance()
    assert list(record) == PROVENANCE_KEYS
    assert record["baseline_version"] == "remitbench-abstaining-baseline-v1"
    assert record["model"] == "some-model"
    assert record["model_digest"] == "sha256:abc"
    expected_host = hashlib.sha256("http://user:secret@model.example:11434".encode("utf-8")).hexdigest()
    assert record["host_sha256"] == expected_host
    assert record["prompt_sha256"] == hashlib.sha256(_prompt_text().encode("utf-8")).hexdigest()
    assert "secret" not in json.dumps(record)
