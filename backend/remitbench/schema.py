import json
import re
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import Credit, Customer, Invoice, Payment, RemittanceEmail


SCHEMA_VERSION = 1
VARIANT_KINDS = ("original", "resample", "human_paraphrase", "llm_paraphrase", "twin", "noise")
GOLD_DECISIONS = ("allocate", "review")
REVIEW_FAMILIES = (
    "ambiguous_allocation",
    "conflicting_evidence",
    "missing_document",
    "unsupported_payer",
    "amount_mismatch",
    "ineligible_record",
    "currency_mismatch",
    "other",
)
SEED_ID_PATTERN = re.compile(r"[A-Z]{1,4}[0-9]{2,4}")
AUTHOR_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,16}")


class Variant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["original", "resample", "human_paraphrase", "llm_paraphrase", "twin", "noise"]
    index: int = Field(ge=0)
    parent_case_id: Optional[str] = None
    operator: Optional[str] = None
    generator_seed: Optional[int] = None

    @model_validator(mode="after")
    def check_variant(self) -> "Variant":
        if self.kind == "original" and self.parent_case_id is not None:
            raise ValueError("an original case has no parent_case_id")
        if self.kind != "original" and self.parent_case_id is None:
            raise ValueError("a variant case needs parent_case_id")
        if (self.operator is None) != (self.generator_seed is None):
            raise ValueError("operator and generator_seed are set together or not at all")
        return self


class Gold(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["allocate", "review"]
    customer_id: Optional[str] = None
    invoice_ids: List[str] = Field(default_factory=list)
    credit_ids: List[str] = Field(default_factory=list)
    review_family: Optional[
        Literal[
            "ambiguous_allocation",
            "conflicting_evidence",
            "missing_document",
            "unsupported_payer",
            "amount_mismatch",
            "ineligible_record",
            "currency_mismatch",
            "other",
        ]
    ] = None
    rationale: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_gold(self) -> "Gold":
        if self.decision == "allocate" and (self.customer_id is None or not self.invoice_ids):
            raise ValueError("an allocate label needs customer_id and at least one invoice")
        if self.decision == "allocate" and self.review_family is not None:
            raise ValueError("an allocate label has no review_family")
        if self.decision == "review" and (
            self.customer_id is not None or self.invoice_ids or self.credit_ids
        ):
            raise ValueError("a review label carries no allocation")
        if self.decision == "review" and self.review_family is None:
            raise ValueError("a review label needs review_family")
        if len(set(self.invoice_ids)) != len(self.invoice_ids):
            raise ValueError("duplicate invoice in the label")
        if len(set(self.credit_ids)) != len(self.credit_ids):
            raise ValueError("duplicate credit in the label")
        return self


class BenchCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    case_id: str
    seed_id: str
    author_id: str
    variant: Variant
    payment: Payment
    related_payments: List[Payment] = Field(default_factory=list)
    customers: List[Customer] = Field(min_length=1)
    invoices: List[Invoice] = Field(min_length=1)
    credits: List[Credit] = Field(default_factory=list)
    emails: List[RemittanceEmail] = Field(default_factory=list)
    gold: Gold

    @model_validator(mode="after")
    def check_case(self) -> "BenchCase":
        if SEED_ID_PATTERN.fullmatch(self.seed_id) is None:
            raise ValueError("seed_id must be 1 to 4 capital letters followed by 2 to 4 digits")
        if AUTHOR_ID_PATTERN.fullmatch(self.author_id) is None:
            raise ValueError("author_id must be 1 to 16 letters, digits, hyphens or underscores")
        expected = f"{self.seed_id}.{self.variant.kind}.{self.variant.index}"
        if self.case_id != expected:
            raise ValueError(f"case_id must be {expected}")
        if self.variant.parent_case_id is not None and not self.variant.parent_case_id.startswith(
            f"{self.seed_id}."
        ):
            raise ValueError("parent_case_id must belong to the same seed")
        return self


def dump_case(case: BenchCase) -> str:
    return json.dumps(case.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def write_case(case: BenchCase, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump_case(case).encode("utf-8"))


def load_case(path: Path) -> BenchCase:
    return BenchCase.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_cases(directory: Path) -> List[BenchCase]:
    cases: List[BenchCase] = []
    seen = set()
    for path in sorted(directory.rglob("*.json")):
        case = load_case(path)
        if case.case_id in seen:
            raise ValueError(f"duplicate case_id {case.case_id}")
        seen.add(case.case_id)
        cases.append(case)
    return sorted(cases, key=lambda case: case.case_id)
