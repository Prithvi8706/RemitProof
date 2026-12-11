import hashlib
from decimal import Decimal
from pathlib import Path

import pytest

from remitbench.expand import (
    DISTRACTOR_COUNT,
    TWIN_RATIONALE_COMPETITOR,
    TWIN_RATIONALE_NO_REMITTANCE,
    draw,
    expand_seed,
    expand_tree,
    fragments,
    has_partial_mentions,
    noise_distractors,
    noise_reorder,
    resample,
    twin_ambiguous,
)
from remitbench.oracle import eligible_invoices, valid_allocations
from remitbench.schema import Gold, Variant, dump_case, load_case, write_case
from remitbench.validate import validate_cases
from scripts.remitbench_expand import main


EXAMPLES = Path(__file__).resolve().parents[2] / "bench" / "examples"
SEED = 20261113
TREE_SHA256 = "9d7991a7baf7cc20d5f491eccf3922baa30213e0716999d2de0d73c458f0dbc9"
EXPECTED_COUNTS = {
    "noise_distractors": 3,
    "noise_reorder": 3,
    "resample_ids": 9,
    "twin_competitor": 1,
    "twin_no_remittance": 1,
}


def _example(name):
    return load_case(EXAMPLES / f"{name}.json")


def _tree_hash(root):
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.json")):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _with_body(case, body):
    emails = list(case.emails)
    emails[0] = emails[0].model_copy(update={"body": body})
    return case.model_copy(update={"emails": emails})


def _human(parent, kind, index, **changes):
    update = {
        "case_id": f"{parent.seed_id}.{kind}.{index}",
        "variant": Variant(kind=kind, index=index, parent_case_id=parent.case_id),
    }
    update.update(changes)
    return parent.model_copy(update=update)


def _made(variants):
    return [(case.variant.kind, case.variant.index, case.variant.operator) for case in variants]


def test_draw_and_fragments_are_pinned():
    assert draw("a", 10) == 0
    assert draw("remitbench", 1000) == 137
    assert draw("20261113:EX01:resample:0:HF/26-27/0412:0:3", 10) == 7
    assert fragments("HF/26-27/0412") == ["0412"]
    assert fragments("RCPT-EX01") == ["EX01"]
    assert fragments("CN-88") == []
    assert fragments("C-HARBOUR") == []


def test_operators_applied_to_each_example():
    common = [
        ("resample", 0, "resample_ids"),
        ("resample", 1, "resample_ids"),
        ("resample", 2, "resample_ids"),
        ("noise", 0, "noise_reorder"),
        ("noise", 1, "noise_distractors"),
    ]
    assert _made(expand_seed(_example("EX01"), SEED)) == common + [("twin", 0, "twin_no_remittance")]
    assert _made(expand_seed(_example("EX02"), SEED)) == common
    assert _made(expand_seed(_example("EX03"), SEED)) == common + [("twin", 0, "twin_competitor")]


def test_expansion_of_the_examples_is_pinned_and_repeatable(tmp_path):
    assert expand_tree(EXAMPLES, tmp_path / "one", SEED) == (3, 20, EXPECTED_COUNTS)
    assert sorted(path.name for path in (tmp_path / "one" / "EX02").iterdir()) == [
        "noise.0.json",
        "noise.1.json",
        "original.0.json",
        "resample.0.json",
        "resample.1.json",
        "resample.2.json",
    ]
    expand_tree(EXAMPLES, tmp_path / "two", SEED)
    expand_tree(EXAMPLES, tmp_path / "other", SEED + 1)
    assert _tree_hash(tmp_path / "one") == TREE_SHA256
    assert _tree_hash(tmp_path / "two") == TREE_SHA256
    assert _tree_hash(tmp_path / "other") != TREE_SHA256


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_every_variant_validates_and_records_how_it_was_made(name):
    original = _example(name)
    variants = expand_seed(original, SEED)
    assert validate_cases([original, *variants]) == []
    for variant in variants:
        assert variant.variant.parent_case_id == original.case_id
        assert variant.variant.generator_seed == SEED
        assert variant.seed_id == original.seed_id
        assert variant.author_id == original.author_id


def test_resample_renames_every_occurrence_and_keeps_the_structure():
    original = _example("EX01")
    variant = resample(original, 0, SEED)
    text = dump_case(variant)
    for old in ("HF/26-27/0412", "HF/26-27/0431", "HF/26-27/0440", "RCPT-EX01", "MAIL-EX01-1"):
        assert old not in text
    assert [invoice.invoice_id for invoice in variant.invoices] == [
        "HF/70-74/4850",
        "HF/95-62/4799",
        "HF/15-39/2079",
    ]
    assert variant.gold.invoice_ids == ["HF/70-74/4850", "HF/95-62/4799"]
    assert "This clears bills HF/70-74/4850 and HF/95-62/4799." in variant.emails[0].body
    assert "HF/15-39/2079" in variant.emails[0].body
    assert [customer.customer_id for customer in variant.customers] == ["C-HARBOUR"]
    assert [invoice.amount for invoice in variant.invoices] == [
        invoice.amount for invoice in original.invoices
    ]
    assert len(valid_allocations(variant)) == 2
    assert len(valid_allocations(original)) == 2
    assert resample(original, 1, SEED).invoices[0].invoice_id != variant.invoices[0].invoice_id


def test_resample_renames_linked_fields_and_the_narration():
    variant = resample(_example("EX03"), 0, SEED)
    invoice = variant.invoices[0]
    credit = variant.credits[0]
    assert credit.invoice_id == invoice.invoice_id
    assert credit.invoice_id != "EC-3301"
    assert variant.gold.credit_ids == [credit.credit_id]
    assert credit.credit_id != "CN-88"
    assert variant.payment.remittance_reference == f"{invoice.invoice_id} less {credit.credit_id}"
    assert variant.payment.bank_reference == "RTGS-UTIB26279004418"


def test_resample_is_skipped_when_a_message_shortens_an_id():
    original = _example("EX01")
    shortened = _with_body(original, "This clears HF/26-27/0412 and 0431. 0440 will follow.")
    assert has_partial_mentions(shortened) is True
    assert resample(shortened, 0, SEED) is None
    assert [case.variant.kind for case in expand_seed(shortened, SEED)] == ["noise", "noise", "twin"]
    assert has_partial_mentions(original) is False
    assert has_partial_mentions(_with_body(original, "Paid 10412 against HF/26-27/0412.")) is False


def test_noise_reorder_keeps_every_record_and_the_label():
    original = _example("EX01")
    variant = noise_reorder(original, SEED)
    assert variant.case_id == "EX01.noise.0"
    assert [invoice.invoice_id for invoice in variant.invoices] == [
        "HF/26-27/0431",
        "HF/26-27/0440",
        "HF/26-27/0412",
    ]
    assert {invoice.invoice_id for invoice in variant.invoices} == {
        invoice.invoice_id for invoice in original.invoices
    }
    assert variant.gold == original.gold
    assert variant.emails == original.emails
    assert variant.payment == original.payment


@pytest.mark.parametrize("name", ["EX01", "EX02", "EX03"])
def test_noise_distractors_adds_invoices_that_cannot_take_part(name):
    original = _example(name)
    variant = noise_distractors(original, SEED)
    assert DISTRACTOR_COUNT == 8
    original_ids = {invoice.invoice_id for invoice in original.invoices}
    added = [invoice for invoice in variant.invoices if invoice.invoice_id not in original_ids]
    assert len(added) == 8
    ids = [invoice.invoice_id for invoice in variant.invoices]
    assert len(ids) == len(set(ids))
    ceiling = original.payment.amount + sum((credit.amount for credit in original.credits), Decimal(0))
    descriptions = {invoice.description for invoice in original.invoices}
    for invoice in added:
        assert invoice.amount > ceiling
        assert invoice.customer_id == original.invoices[0].customer_id
        assert invoice.status == "open"
        assert invoice.issue_date < original.payment.date
        assert invoice.description in descriptions
    assert len(eligible_invoices(variant)) == len(eligible_invoices(original)) + 8
    assert valid_allocations(variant) == valid_allocations(original)
    assert variant.gold == original.gold


def test_no_distractors_when_the_ledger_would_pass_the_oracle_limit():
    original = _example("EX02")

    def padded(count):
        extra = [
            original.invoices[0].model_copy(
                update={"invoice_id": f"NG-{900 + number}", "amount": Decimal("90000.00")}
            )
            for number in range(count)
        ]
        return original.model_copy(update={"invoices": list(original.invoices) + extra})

    assert noise_distractors(padded(13), SEED) is not None
    larger = padded(14)
    assert noise_distractors(larger, SEED) is None
    assert [case.variant.operator for case in expand_seed(larger, SEED)] == [
        "resample_ids",
        "resample_ids",
        "resample_ids",
        "noise_reorder",
    ]


def test_twin_without_remittance():
    original = _example("EX01")
    twin = twin_ambiguous(original, SEED)
    assert twin.case_id == "EX01.twin.0"
    assert twin.variant.operator == "twin_no_remittance"
    assert twin.emails == []
    assert twin.payment.remittance_reference == ""
    assert twin.invoices == original.invoices
    assert twin.gold.decision == "review"
    assert twin.gold.review_family == "ambiguous_allocation"
    assert twin.gold.rationale == TWIN_RATIONALE_NO_REMITTANCE
    assert len(valid_allocations(twin)) == 2


def test_twin_with_a_competing_invoice():
    original = _example("EX03")
    twin = twin_ambiguous(original, SEED)
    assert twin.variant.operator == "twin_competitor"
    assert twin.gold.rationale == TWIN_RATIONALE_COMPETITOR
    assert twin.payment.remittance_reference == ""
    assert twin.credits == original.credits
    original_ids = {invoice.invoice_id for invoice in original.invoices}
    added = [invoice for invoice in twin.invoices if invoice.invoice_id not in original_ids]
    assert [invoice.amount for invoice in added] == [Decimal("47250.00")]
    assert len(valid_allocations(twin)) == 2


def test_twin_of_a_single_invoice_payment_adds_two_halves():
    example = _example("EX03")
    original = example.model_copy(
        update={
            "payment": example.payment.model_copy(
                update={"amount": Decimal("12000.01"), "remittance_reference": "EC-3302"}
            ),
            "invoices": [
                example.invoices[0],
                example.invoices[1].model_copy(update={"amount": Decimal("12000.01")}),
            ],
            "gold": Gold(
                decision="allocate",
                customer_id="C-ELMSWOOD",
                invoice_ids=["EC-3302"],
                rationale="The narration names the invoice.",
            ),
        }
    )
    assert len(valid_allocations(original)) == 1
    twin = twin_ambiguous(original, SEED)
    original_ids = {invoice.invoice_id for invoice in original.invoices}
    added = [invoice for invoice in twin.invoices if invoice.invoice_id not in original_ids]
    assert [invoice.amount for invoice in added] == [Decimal("6000.00"), Decimal("6000.01")]
    assert len(valid_allocations(twin)) == 2


def test_no_generated_twin_for_a_review_seed_or_when_the_bank_reference_names_a_record():
    assert twin_ambiguous(_example("EX02"), SEED) is None
    example = _example("EX03")
    for reference in ("RTGS EC-3301", "RTGS/3301/OCT"):
        changed = example.model_copy(
            update={"payment": example.payment.model_copy(update={"bank_reference": reference})}
        )
        assert twin_ambiguous(changed, SEED) is None


def test_tree_passes_human_variants_through_and_rejects_reserved_ones(tmp_path):
    original = _example("EX01")
    paraphrase = _with_body(
        _human(original, "human_paraphrase", 0, author_id="A2"),
        "Sent 1,84,500 today against HF/26-27/0412 and HF/26-27/0431. "
        "HF/26-27/0440 waits for goods receipt and will be paid later. Meenal",
    )
    hand_twin = _human(
        original,
        "twin",
        1,
        gold=Gold(
            decision="review",
            review_family="conflicting_evidence",
            rationale="The hand-written twin contradicts the ledger.",
        ),
    )
    source = tmp_path / "source"
    write_case(original, source / "EX01" / "original.0.json")
    write_case(paraphrase, source / "EX01" / "human_paraphrase.0.json")
    write_case(hand_twin, source / "EX01" / "twin.1.json")
    out = tmp_path / "out"
    assert expand_tree(source, out, SEED)[:2] == (3, 9)
    assert load_case(out / "EX01" / "human_paraphrase.0.json") == paraphrase
    assert load_case(out / "EX01" / "twin.1.json") == hand_twin
    assert load_case(out / "EX01" / "twin.0.json").variant.operator == "twin_no_remittance"

    for kind, index in (("noise", 0), ("resample", 5), ("twin", 0)):
        reserved_source = tmp_path / f"source-{kind}-{index}"
        write_case(original, reserved_source / "EX01" / "original.0.json")
        write_case(_human(original, kind, index), reserved_source / "EX01" / f"{kind}.{index}.json")
        reserved_out = tmp_path / f"out-{kind}-{index}"
        with pytest.raises(ValueError, match="reserved for generated variants"):
            expand_tree(reserved_source, reserved_out, SEED)
        assert not reserved_out.exists()


def test_only_an_original_can_be_expanded():
    with pytest.raises(ValueError, match="EX01.noise.0: only an original case can be expanded"):
        expand_seed(noise_reorder(_example("EX01"), SEED), SEED)


def test_command_line(tmp_path, capsys):
    out = tmp_path / "out"
    argv = ["--source", str(EXAMPLES), "--out", str(out), "--generator-seed", str(SEED)]
    assert main(argv) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"read 3 cases, wrote 20 cases to {out.resolve()}",
        "noise_distractors: 3",
        "noise_reorder: 3",
        "resample_ids: 9",
        "twin_competitor: 1",
        "twin_no_remittance: 1",
    ]
    assert _tree_hash(out) == TREE_SHA256
    assert main(argv) == 2
    assert capsys.readouterr().out.startswith("refusing to write into a non-empty directory: ")
