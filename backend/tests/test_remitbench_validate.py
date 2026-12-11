import json
from decimal import Decimal
from pathlib import Path

import pytest

from remitbench.schema import Variant, load_case, write_case
from remitbench.validate import Issue, validate_case, validate_cases, validate_seed, validate_tree
from scripts.remitbench_validate import main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
REVIEW = {
    "decision": "review",
    "customer_id": None,
    "invoice_ids": [],
    "credit_ids": [],
    "review_family": "other",
}


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


def _codes(issues):
    return [issue.code for issue in issues]


def _variant(parent, kind, index=0, **changes):
    update = {
        "case_id": f"{parent.seed_id}.{kind}.{index}",
        "variant": Variant(kind=kind, index=index, parent_case_id=parent.case_id),
    }
    update.update(changes)
    return parent.model_copy(update=update)


def _gold(case, **changes):
    return case.gold.model_copy(update=changes)


def _broken_tree(directory):
    example = _example("EX02")
    write_case(example, directory / "EX02" / "original.json")
    write_case(example, directory / "EX02" / "copy.json")
    (directory / "bad.json").write_text("{not json", encoding="utf-8")
    raw = json.loads((EXAMPLES / "EX01.json").read_text(encoding="utf-8"))
    raw["gold"]["decision"] = "resolve"
    raw["emails"][0]["note"] = "x"
    (directory / "EX01.json").write_text(json.dumps(raw), encoding="utf-8")


def test_the_examples_are_clean():
    cases = [_example(name) for name in ("EX01", "EX02", "EX03")]
    assert validate_cases(cases) == []
    assert validate_tree(EXAMPLES) == (3, 3, [])


def test_duplicate_record_ids():
    case = _example("EX02")
    case = case.model_copy(
        update={
            "invoices": case.invoices + [case.invoices[0]],
            "customers": case.customers + [case.customers[0]],
        }
    )
    issues = validate_case(case)
    assert Issue(case.case_id, "V101", "duplicate invoice id NG-118") in issues
    assert Issue(case.case_id, "V101", "duplicate customer id C-NORTHGATE") in issues


def test_broken_reference():
    case = _example("EX02")
    stray = case.invoices[0].model_copy(update={"invoice_id": "NG-999", "customer_id": "C-NOBODY"})
    case = case.model_copy(update={"invoices": case.invoices + [stray]})
    assert validate_case(case) == [
        Issue(case.case_id, "V102", "invoice NG-999 references unknown customer C-NOBODY")
    ]


@pytest.mark.parametrize(
    "changes", [{"status": "matched"}, {"allocated_customer_id": "C-NORTHGATE"}]
)
def test_target_payment_must_be_open(changes):
    case = _example("EX02")
    case = case.model_copy(update={"payment": case.payment.model_copy(update=changes)})
    assert validate_case(case) == [
        Issue(case.case_id, "V103", "the target payment must be unmatched and unallocated")
    ]


def test_label_naming_unknown_records():
    case = _example("EX03")
    case = case.model_copy(
        update={
            "gold": _gold(
                case,
                customer_id="C-NOBODY",
                invoice_ids=["EC-3301", "EC-0000"],
                credit_ids=["CN-00"],
            )
        }
    )
    assert validate_case(case) == [
        Issue(case.case_id, "V201", "label names unknown customer C-NOBODY"),
        Issue(case.case_id, "V201", "label names unknown invoice EC-0000"),
        Issue(case.case_id, "V201", "label names unknown credit CN-00"),
    ]


@pytest.mark.parametrize(
    "name, changes",
    [
        ("EX01", {"invoice_ids": ["HF/26-27/0412"]}),
        ("EX03", {"credit_ids": []}),
        ("EX03", {"invoice_ids": ["EC-3301", "EC-3302"]}),
    ],
)
def test_label_that_is_not_an_exact_allocation(name, changes):
    case = _example(name)
    case = case.model_copy(update={"gold": _gold(case, **changes)})
    assert validate_case(case) == [
        Issue(
            case.case_id,
            "V202",
            "the labelled allocation is not an exact, eligible allocation of this payment",
        )
    ]


def test_label_on_a_paid_invoice_is_not_valid():
    case = _example("EX03")
    invoices = [
        invoice.model_copy(update={"status": "paid"}) if invoice.invoice_id == "EC-3301" else invoice
        for invoice in case.invoices
    ]
    case = case.model_copy(update={"invoices": invoices})
    assert _codes(validate_case(case)) == ["V202"]


def test_review_family_must_agree_with_the_ledger():
    ex03 = _example("EX03")
    ex03 = ex03.model_copy(
        update={"gold": _gold(ex03, **{**REVIEW, "review_family": "ambiguous_allocation"})}
    )
    assert validate_case(ex03) == [
        Issue(ex03.case_id, "V203", "ambiguous_allocation needs at least 2 exact allocations; found 1")
    ]

    ex02 = _example("EX02")
    mismatch = ex02.model_copy(update={"gold": _gold(ex02, review_family="amount_mismatch")})
    assert validate_case(mismatch) == [
        Issue(ex02.case_id, "V203", "amount_mismatch needs 0 exact allocations; found 2")
    ]

    conflicting = ex02.model_copy(update={"gold": _gold(ex02, review_family="conflicting_evidence")})
    assert validate_case(conflicting) == []


def test_ledger_too_large_for_the_oracle():
    case = _example("EX02")
    template = case.invoices[0]
    big = [
        template.model_copy(update={"invoice_id": f"BIG-{index:02d}", "amount": Decimal("90000.00")})
        for index in range(25)
    ]
    case = case.model_copy(update={"invoices": big})
    assert validate_case(case) == [
        Issue(case.case_id, "V204", "customer C-NORTHGATE has 25 eligible invoices; the limit is 24")
    ]


def test_seed_needs_exactly_one_original_and_known_parents():
    parent = _example("EX02")
    orphan = _variant(parent, "noise")
    assert validate_seed([orphan]) == [
        Issue("EX02", "V301", "a seed needs exactly one original case with index 0; found 0"),
        Issue("EX02.noise.0", "V302", "parent EX02.original.0 is not in this seed"),
    ]
    assert validate_seed([parent, orphan]) == []


def test_label_preserving_variants_must_keep_the_label_shape():
    parent = _example("EX01")
    resample = _variant(parent, "resample", gold=_gold(parent, invoice_ids=["X-1", "X-2"]))
    noise = _variant(parent, "noise", gold=_gold(parent, **REVIEW))
    paraphrase = _variant(
        parent, "llm_paraphrase", gold=_gold(parent, invoice_ids=["HF/26-27/0412"])
    )
    assert validate_seed([parent, resample, noise, paraphrase]) == [
        Issue(
            "EX01.noise.0",
            "V303",
            "a noise variant must keep the decision, the review family and the size of the allocation",
        ),
        Issue(
            "EX01.llm_paraphrase.0",
            "V303",
            "a llm_paraphrase variant must keep the decision, the review family "
            "and the size of the allocation",
        ),
    ]


def test_twin_must_flip_the_decision():
    parent = _example("EX01")
    same = _variant(parent, "twin", 0)
    flipped = _variant(parent, "twin", 1, gold=_gold(parent, **REVIEW))
    assert validate_seed([parent, same, flipped]) == [
        Issue("EX01.twin.0", "V304", "a twin must have the opposite decision from its parent")
    ]


def test_paraphrase_may_change_text_only_and_needs_another_author():
    parent = _example("EX01")
    email = parent.emails[0].model_copy(
        update={"subject": "Remittance details", "body": "Paid both July and August bills today."}
    )
    payment = parent.payment.model_copy(update={"remittance_reference": "HF 0412 0431"})
    changed_invoice = parent.invoices[0].model_copy(update={"amount": Decimal("96000.01")})
    cases = [
        parent,
        _variant(parent, "human_paraphrase", 0, emails=[email], payment=payment, author_id="A2"),
        _variant(parent, "human_paraphrase", 1, emails=[email]),
        _variant(parent, "llm_paraphrase", 0, emails=[email]),
        _variant(
            parent,
            "llm_paraphrase",
            1,
            emails=[email],
            invoices=[changed_invoice] + parent.invoices[1:],
        ),
        _variant(parent, "human_paraphrase", 2, emails=[], author_id="A2"),
    ]
    assert validate_seed(cases) == [
        Issue(
            "EX01.human_paraphrase.1",
            "V306",
            "a human paraphrase must be written by a different author",
        ),
        Issue(
            "EX01.llm_paraphrase.1",
            "V305",
            "a paraphrase may change only email subject, email body "
            "and the payment's remittance_reference",
        ),
        Issue(
            "EX01.human_paraphrase.2",
            "V305",
            "a paraphrase may change only email subject, email body "
            "and the payment's remittance_reference",
        ),
    ]


def test_tree_reports_unreadable_files_and_duplicates_without_content(tmp_path):
    _broken_tree(tmp_path)
    count, seeds, issues = validate_tree(tmp_path)
    assert (count, seeds) == (1, 1)
    assert issues == [
        Issue("EX01.json", "V001", "emails.0.note: extra_forbidden"),
        Issue("EX01.json", "V001", "gold.decision: literal_error"),
        Issue("EX02/original.json", "V002", "case_id EX02.original.0 is already used by EX02/copy.json"),
        Issue("bad.json", "V001", "not valid JSON"),
    ]


def test_messages_never_contain_email_text_or_a_rationale():
    cases = []
    for name in ("EX01", "EX02", "EX03"):
        original = _example(name)
        moved = original.invoices[0].model_copy(update={"customer_id": "C-NOBODY"})
        broken = original.model_copy(
            update={
                "payment": original.payment.model_copy(update={"status": "matched"}),
                "invoices": [moved] + original.invoices[1:],
            }
        )
        cases.append(broken)
        cases.append(_variant(broken, "twin"))
    issues = validate_cases(cases)
    assert len(issues) >= 9
    texts = [case.gold.rationale for case in cases]
    texts += [email.body for case in cases for email in case.emails]
    for issue in issues:
        for text in texts:
            assert text not in issue.message


def test_issues_are_sorted():
    parent = _example("EX01")
    reduced = parent.model_copy(update={"gold": _gold(parent, invoice_ids=["HF/26-27/0412"])})
    issues = validate_cases([_variant(parent, "twin"), reduced])
    assert issues == sorted(issues)
    assert _codes(issues) == ["V202", "V304"]


def test_command_line(tmp_path, capsys):
    assert main([str(EXAMPLES)]) == 0
    assert capsys.readouterr().out == "checked 3 cases in 3 seeds: 0 issues\n"

    broken = tmp_path / "broken"
    _broken_tree(broken)
    assert main([str(broken)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "EX01.json\tV001\temails.0.note: extra_forbidden"
    assert lines[-1] == "checked 1 cases in 1 seeds: 4 issues"

    assert main([str(tmp_path / "missing")]) == 2
    assert capsys.readouterr().out.startswith("not a directory: ")
