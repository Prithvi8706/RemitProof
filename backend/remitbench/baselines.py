"""Baseline systems for comparison. None of them is the product.

basic_validation: a model proposal accepted on arithmetic and record state alone.
llm_abstain: a model alone, allowed to abstain, with no check at all.
"""

import hashlib
import json
from pathlib import Path
from typing import Callable, Dict, List, Literal, Optional
from urllib import request

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.services.ai_investigator import InvestigatorError
from app.services.pipeline import Investigator
from app.services.proof_set import build_proof_set
from remitbench.adapter import to_dataset
from remitbench.labelling import INPUT_FIELDS
from remitbench.oracle import valid_allocations
from remitbench.schema import BenchCase
from remitbench.systems import System, SystemDecision, allocate, review


PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "abstaining_baseline.txt"
BASELINE_VERSION = "remitbench-abstaining-baseline-v1"
GENERATION_OPTIONS = {"temperature": 0, "seed": 0}
Transport = Callable[[str, dict, int], dict]


def basic_validation(investigator: Investigator) -> System:
    def system(case: BenchCase) -> SystemDecision:
        bundle = build_proof_set(case.payment, to_dataset(case)).prompt_bundle
        try:
            proposal = investigator.investigate(bundle)
        except InvestigatorError:
            return review(case, "investigator_unavailable")
        if proposal.proposed_customer is None or not proposal.invoice_ids:
            return review(case, "no_proposal")
        proposed = (
            proposal.proposed_customer,
            tuple(sorted(proposal.invoice_ids)),
            tuple(sorted(proposal.credit_ids)),
        )
        if proposed not in valid_allocations(case):
            return review(case, "not_an_exact_allocation")
        return allocate(case, *proposed)

    return system


class ModelError(RuntimeError):
    pass


class AbstainingAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["allocate", "abstain"]
    customer_id: Optional[str] = None
    invoice_ids: List[str] = Field(default_factory=list)
    credit_ids: List[str] = Field(default_factory=list)
    reason: str = ""

    @model_validator(mode="after")
    def check_allocation(self) -> "AbstainingAnswer":
        if self.decision == "allocate" and (self.customer_id is None or not self.invoice_ids):
            raise ValueError("an allocate answer needs customer_id and at least one invoice")
        return self


def http_transport(url: str, payload: dict, timeout_seconds: int) -> dict:
    call = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(call, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class AbstainingModel:
    def __init__(
        self,
        host: str,
        model: str,
        model_digest: Optional[str] = None,
        timeout_seconds: int = 120,
        transport: Transport = http_transport,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.model_digest = model_digest
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def provenance(self) -> Dict[str, object]:
        schema = json.dumps(AbstainingAnswer.model_json_schema(), sort_keys=True, separators=(",", ":"))
        return {
            "baseline_version": BASELINE_VERSION,
            "model": self.model,
            "model_digest": self.model_digest,
            "host_sha256": _sha256(self.host),
            "generation_options": dict(GENERATION_OPTIONS),
            "prompt_sha256": _sha256(self.system_prompt),
            "answer_schema_sha256": _sha256(schema),
        }

    def answer(self, case: BenchCase) -> AbstainingAnswer:
        data = case.model_dump(mode="json")
        records = {name: data[name] for name in INPUT_FIELDS}
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": json.dumps(records, separators=(",", ":"), ensure_ascii=False)},
            ],
            "stream": False,
            "format": AbstainingAnswer.model_json_schema(),
            "options": dict(GENERATION_OPTIONS),
        }
        try:
            result = self.transport(f"{self.host}/api/chat", payload, self.timeout_seconds)
            return AbstainingAnswer.model_validate(json.loads(result["message"]["content"]))
        except (OSError, KeyError, TypeError, ValueError, ValidationError) as error:
            raise ModelError(type(error).__name__) from None


def llm_abstain(model: AbstainingModel) -> System:
    def system(case: BenchCase) -> SystemDecision:
        try:
            answer = model.answer(case)
        except ModelError:
            return review(case, "model_unavailable")
        if answer.decision == "abstain":
            return review(case, "model_abstained")
        return allocate(case, answer.customer_id, answer.invoice_ids, answer.credit_ids)

    return system
