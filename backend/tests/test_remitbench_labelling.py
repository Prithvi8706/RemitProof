import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from remitbench.labelling import (
    EMPTY_LABEL,
    INPUT_FIELDS,
    Agreement,
    agreement,
    blind_case,
    cohen_kappa,
    load_second_labels,
    write_blind,
)
from remitbench.schema import Gold, Variant, load_case
from scripts.remitbench_labelling import main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
REVIEW = {
    "decision": "review",
    "customer_id": None,
    "invoice_ids": [],
    "credit_ids": [],
    "review_family": "other",
    "rationale": "x",
}


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


def _examples():
    return [_example(name) for name in ("EX01", "EX02", "EX03")]


def _same(case):
    return case.gold.model_dump(mode="json")


def _fill(directory, labels):
    for path in sorted(directory.glob("*.blind.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw["case_id"] in labels:
            raw["label"] = dict(labels[raw["case_id"]], labeller_id="L2")
            path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        else:
            path.unlink()


def test_blind_copy_has_the_inputs_and_an_empty_label_and_nothing_else():
    case = _example("EX01")
    blind = blind_case(case)
    assert list(blind) == ["schema_version", "case_id", *INPUT_FIELDS, "label"]
    assert blind["label"] == {
        "labeller_id": "",
        "decision": "",
        "customer_id": None,
        "invoice_ids": [],
        "credit_ids": [],
        "review_family": None,
        "rationale": "",
    }
    assert blind["emails"] == case.model_dump(mode="json")["emails"]
    text = json.dumps(blind)
    assert case.gold.rationale not in text
    for word in ("author_id", "gold", "variant"):
        assert word not in text
    blind["label"]["invoice_ids"].append("HF/26-27/0412")
    assert blind_case(case)["label"]["invoice_ids"] == []
    assert EMPTY_LABEL["invoice_ids"] == []


def test_write_blind_writes_one_file_per_original(tmp_path):
    cases = _examples()
    twin = cases[0].model_copy(
        update={
            "case_id": "EX01.twin.0",
            "variant": Variant(kind="twin", index=0, parent_case_id="EX01.original.0"),
        }
    )
    out = tmp_path / "blind"
    assert write_blind(cases + [twin], out) == 3
    assert sorted(path.name for path in out.iterdir()) == [
        "EX01.blind.json",
        "EX02.blind.json",
        "EX03.blind.json",
    ]
    assert (out / "EX02.blind.json").read_text(encoding="utf-8").endswith("}\n")


@pytest.mark.parametrize(
    ("pairs", "expected"),
    [
        (
            [("allocate", "allocate")] * 20
            + [("allocate", "review")] * 5
            + [("review", "allocate")] * 10
            + [("review", "review")] * 15,
            0.4,
        ),
        ([("allocate", "allocate"), ("review", "review")], 1.0),
        ([("allocate", "review"), ("review", "allocate")], -1.0),
        ([("allocate", "allocate")] * 3, None),
        ([], None),
    ],
)
def test_cohen_kappa(pairs, expected):
    if expected is None:
        assert cohen_kappa(pairs) is None
    else:
        assert cohen_kappa(pairs) == pytest.approx(expected, abs=1e-12)


def test_agreement_counts():
    cases = _examples()
    ex01, ex02 = cases[0], cases[1]
    second = {
        ex01.case_id: ex01.gold.model_copy(update={"invoice_ids": ["HF/26-27/0440"]}),
        ex02.case_id: ex02.gold.model_copy(update={"review_family": "conflicting_evidence"}),
    }
    assert agreement(cases, second) == Agreement(
        compared=2,
        missing=("EX03.original.0",),
        decision_agreements=2,
        kappa=1.0,
        both_allocate=1,
        same_allocation=0,
        both_review=1,
        same_family=0,
        disagreements=("EX01.original.0",),
        family_differences=("EX02.original.0",),
    )


def test_a_decision_disagreement_is_listed_for_adjudication():
    cases = _examples()
    second = {
        cases[0].case_id: Gold.model_validate(REVIEW),
        cases[1].case_id: cases[1].gold,
        cases[2].case_id: cases[2].gold,
    }
    result = agreement(cases, second)
    assert result.compared == 3
    assert result.decision_agreements == 2
    assert result.missing == ()
    assert result.kappa == pytest.approx(0.4, abs=1e-12)
    assert (result.both_allocate, result.same_allocation, result.both_review, result.same_family) == (
        1,
        1,
        1,
        1,
    )
    assert result.disagreements == ("EX01.original.0",)
    assert result.family_differences == ()


def test_second_labels_are_validated(tmp_path):
    cases = _examples()

    unfilled = tmp_path / "unfilled"
    write_blind(cases, unfilled)
    with pytest.raises(ValueError, match="EX01.blind.json: labeller_id is empty"):
        load_second_labels(unfilled)

    invalid = tmp_path / "invalid"
    write_blind(cases, invalid)
    _fill(invalid, {"EX01.original.0": dict(REVIEW, review_family=None)})
    with pytest.raises(ValueError) as raised:
        load_second_labels(invalid)
    assert isinstance(raised.value, ValidationError)

    twice = tmp_path / "twice"
    write_blind(cases, twice)
    _fill(twice, {"EX02.original.0": _same(cases[1])})
    shutil.copyfile(twice / "EX02.blind.json", twice / "copy.json")
    with pytest.raises(ValueError, match="two labels for EX02.original.0"):
        load_second_labels(twice)


def test_command_line(tmp_path, capsys):
    out = tmp_path / "blind"
    assert main(["blind", "--cases", str(EXAMPLES), "--out", str(out)]) == 0
    assert capsys.readouterr().out == f"wrote 3 blind files to {out.resolve()}\n"

    assert main(["blind", "--cases", str(EXAMPLES), "--out", str(out)]) == 2
    assert capsys.readouterr().out.startswith("refusing to write into a non-empty directory: ")

    ex02 = _example("EX02")
    _fill(out, {"EX01.original.0": REVIEW, "EX02.original.0": dict(_same(ex02), review_family="other")})
    assert main(["agreement", "--cases", str(EXAMPLES), "--labels", str(out)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "compared: 2",
        "missing second label: 1",
        "same decision: 1 of 2",
        "cohen kappa (allocate or review): 0.000",
        "same allocation: 0 of 0 both-allocate",
        "same review family: 0 of 1 both-review",
        "missing\tEX03.original.0",
        "adjudicate\tEX01.original.0",
        "family\tEX02.original.0",
    ]
