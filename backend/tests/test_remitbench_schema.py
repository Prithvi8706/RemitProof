import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from remitbench.schema import (
    GOLD_DECISIONS,
    REVIEW_FAMILIES,
    SCHEMA_VERSION,
    VARIANT_KINDS,
    BenchCase,
    dump_case,
    load_case,
    load_cases,
    write_case,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = REPO_ROOT / "bench" / "examples"
EXAMPLE_SHA256 = {
    "EX01": "8c78a34a95026722f8a9a4d25d39974cfe31c4140c1b82ef179362e255474aeb",
    "EX02": "c8cdce34091bdab68a98f7cbbeb125d4f86c954a84170ce52fb5d6733a670ea0",
    "EX03": "3bb43d908d589b2635646b8215111ca7da0ec37e614e4764f30b85001f46a062",
}


def _raw(name="EX01"):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def test_constants():
    assert SCHEMA_VERSION == 1
    assert VARIANT_KINDS == (
        "original",
        "resample",
        "human_paraphrase",
        "llm_paraphrase",
        "twin",
        "noise",
    )
    assert GOLD_DECISIONS == ("allocate", "review")
    assert REVIEW_FAMILIES == (
        "ambiguous_allocation",
        "conflicting_evidence",
        "missing_document",
        "unsupported_payer",
        "amount_mismatch",
        "ineligible_record",
        "currency_mismatch",
        "other",
    )


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_examples_load_and_dump_byte_for_byte(name):
    path = EXAMPLES / f"{name}.json"
    data = path.read_bytes().replace(b"\r\n", b"\n")
    case = load_case(path)
    assert hashlib.sha256(data).hexdigest() == EXAMPLE_SHA256[name]
    assert case.case_id == f"{name}.original.0"
    assert dump_case(case).encode("utf-8") == data


def test_dump_keeps_field_order_two_decimals_and_one_final_newline():
    text = dump_case(load_case(EXAMPLES / "EX01.json"))
    assert list(json.loads(text)) == [
        "schema_version",
        "case_id",
        "seed_id",
        "author_id",
        "variant",
        "payment",
        "related_payments",
        "customers",
        "invoices",
        "credits",
        "emails",
        "gold",
    ]
    assert '"amount": "184500.00"' in text
    assert text.endswith("}\n")
    assert not text.endswith("\n\n")


def test_non_ascii_text_is_written_as_is(tmp_path):
    raw = _raw()
    raw["emails"][0]["body"] = "Released ₹1,84,500 today."
    case = BenchCase.model_validate(raw)
    path = tmp_path / "deep" / "case.json"
    write_case(case, path)
    assert "₹1,84,500" in dump_case(case)
    assert load_case(path) == case


@pytest.mark.parametrize(
    "key, value",
    [
        ("case_id", "EX01.original.1"),
        ("case_id", "EX09.original.0"),
        ("seed_id", "ex01"),
        ("seed_id", "EX1"),
        ("seed_id", "ABCDE01"),
        ("author_id", ""),
        ("author_id", "has space"),
        ("schema_version", 2),
    ],
)
def test_identifier_rules(key, value):
    raw = _raw()
    raw[key] = value
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)


def test_original_has_no_parent_and_a_variant_needs_one_from_the_same_seed():
    raw = _raw()
    raw["variant"]["parent_case_id"] = "EX01.original.0"
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)

    raw = _raw()
    raw["case_id"] = "EX01.noise.0"
    raw["variant"]["kind"] = "noise"
    raw["variant"]["index"] = 0
    raw["variant"]["parent_case_id"] = None
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)

    raw["variant"]["parent_case_id"] = "EX02.original.0"
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)

    raw["variant"]["parent_case_id"] = "EX01.original.0"
    case = BenchCase.model_validate(raw)
    assert case.variant.kind == "noise"


def test_operator_and_generator_seed_are_set_together():
    raw = _raw()
    raw["case_id"] = "EX01.noise.0"
    raw["variant"] = {
        "kind": "noise",
        "index": 0,
        "parent_case_id": "EX01.original.0",
        "operator": "noise_reorder",
        "generator_seed": None,
    }
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)

    raw["variant"]["generator_seed"] = 7
    BenchCase.model_validate(raw)


@pytest.mark.parametrize(
    "update",
    [
        {"customer_id": None},
        {"invoice_ids": []},
        {"review_family": "other"},
        {"invoice_ids": ["HF/26-27/0412", "HF/26-27/0412"]},
        {"rationale": ""},
        {"decision": "resolve"},
    ],
)
def test_allocate_label_rules(update):
    raw = _raw("EX01")
    raw["gold"].update(update)
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)


@pytest.mark.parametrize(
    "update",
    [
        {"review_family": None},
        {"review_family": "unclear"},
        {"customer_id": "C-NORTHGATE"},
        {"invoice_ids": ["NG-125"]},
        {"credit_ids": ["CN-1"]},
    ],
)
def test_review_label_rules(update):
    raw = _raw("EX02")
    raw["gold"].update(update)
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)


@pytest.mark.parametrize("level", ["top", "gold", "variant", "payment"])
def test_unknown_fields_are_rejected(level):
    raw = _raw()
    target = raw if level == "top" else raw[level]
    target["note"] = "x"
    with pytest.raises(ValidationError):
        BenchCase.model_validate(raw)


def test_load_cases_sorts_by_case_id_and_rejects_duplicates(tmp_path):
    cases = load_cases(EXAMPLES)
    assert [case.case_id for case in cases] == [
        "EX01.original.0",
        "EX02.original.0",
        "EX03.original.0",
    ]

    example = load_case(EXAMPLES / "EX02.json")
    write_case(example, tmp_path / "a" / "one.json")
    write_case(example, tmp_path / "b" / "two.json")
    with pytest.raises(ValueError, match="duplicate case_id EX02.original.0"):
        load_cases(tmp_path)


def test_runtime_code_never_imports_the_benchmark_tooling():
    for path in (REPO_ROOT / "backend" / "app").rglob("*.py"):
        assert "remitbench" not in path.read_text(encoding="utf-8"), path
