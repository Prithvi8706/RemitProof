import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.services.search import search
from scripts.solver_scaling import (
    EXIT_DRIFT,
    EXIT_OK,
    EXIT_USAGE,
    INSTANCES,
    JSON_FILENAME,
    MARKDOWN_FILENAME,
    OUTCOMES,
    PAID,
    REPORT_FORMAT_VERSION,
    SHAPES,
    SIZES,
    amounts_for,
    build_report,
    cell,
    draw,
    ledger,
    main,
    markdown_bytes,
    measure,
    paid_indices,
    report_bytes,
)


REPO_ROOT = Path(__file__).resolve().parents[2]
DOCS = REPO_ROOT / "docs"

JSON_SHA256 = "95ab417aba4d3f6362fda2b03f59629acb498c7aef7b74d5aa5c5576e9997c88"
MARKDOWN_SHA256 = "97d15b897c47a62f168636cc7eaf54374a496a16091cc112291261a3220ddb52"


def _normalized(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _sha256(path: Path) -> str:
    return hashlib.sha256(_normalized(path)).hexdigest()


def _committed() -> dict:
    return json.loads(_normalized(DOCS / JSON_FILENAME).decode("utf-8"))


def _cents(amount: Decimal) -> int:
    return int(amount * 100)


def test_the_grid_keeps_its_values():
    assert SHAPES == ("distinct", "priced", "recurring")
    assert (SIZES, PAID, INSTANCES, REPORT_FORMAT_VERSION) == ((8, 16, 32, 64), (1, 2, 3, 4, 6, 8), 20, 1)
    assert OUTCOMES == ("unique", "ambiguous", "none", "node_budget", "alternative_limit")


def test_draws_are_fixed():
    assert [draw(f"k:{index}", 1, 100) for index in range(5)] == [26, 61, 34, 39, 77]
    assert amounts_for("distinct", 4, 0) == [1633980, 1843238, 1781034, 430267]
    assert amounts_for("priced", 4, 0) == [290000, 245000, 440000, 370000]
    assert amounts_for("recurring", 4, 0) == [424222, 1412987, 424222, 1325403]
    assert paid_indices(16, 4, 0) == [1, 6, 7, 13]
    with pytest.raises(ValueError, match="^unknown shape other$"):
        amounts_for("other", 4, 0)


def test_a_ledger_is_one_customer_and_a_payment_equal_to_the_paid_invoices():
    proof_set = ledger("priced", 16, 4, 3)
    bundle = proof_set.proof_bundle
    assert proof_set.complete is True
    assert proof_set.prompt_bundle is proof_set.proof_bundle
    assert [invoice.invoice_id for invoice in bundle.candidate_invoices] == [f"INV_{index:03d}" for index in range(16)]
    amounts = amounts_for("priced", 16, 3)
    assert [_cents(invoice.amount) for invoice in bundle.candidate_invoices] == amounts
    assert [customer.customer_id for customer in bundle.candidate_customers] == ["CUS_1"]
    assert _cents(bundle.payment.amount) == sum(amounts[index] for index in paid_indices(16, 4, 3))
    assert bundle.candidate_credits == []
    assert bundle.candidate_emails == []


def test_measure_reports_what_search_reports_on_the_small_sizes():
    counts = {outcome: 0 for outcome in OUTCOMES}
    for shape in SHAPES:
        for size in (8, 16):
            for paid in PAID:
                for instance in range(5):
                    proof_set = ledger(shape, size, paid, instance)
                    outcome, nodes = measure(proof_set)
                    assert outcome == search(proof_set).status, (shape, size, paid, instance)
                    assert nodes >= 1
                    counts[outcome] += 1
    assert counts == {"unique": 102, "ambiguous": 78, "none": 0, "node_budget": 0, "alternative_limit": 0}


def test_measure_names_the_two_ways_a_search_ends_unknown():
    out_of_budget = ledger("distinct", 64, 8, 0)
    assert measure(out_of_budget) == ("node_budget", 2000000)
    outcome = search(out_of_budget)
    assert (outcome.status, outcome.detail) == ("unknown", "node_budget")

    over_the_limit = ledger("priced", 64, 8, 0)
    assert measure(over_the_limit) == ("alternative_limit", 33537)
    outcome = search(over_the_limit)
    assert (outcome.status, outcome.detail) == ("unknown", "alternative_limit")


def test_one_cell_by_hand():
    assert cell("distinct", 8, 8, 20) == {
        "shape": "distinct",
        "invoices": 8,
        "paid": 8,
        "instances": 20,
        "unique": 20,
        "ambiguous": 0,
        "none": 0,
        "node_budget": 0,
        "alternative_limit": 0,
        "median_nodes": 17,
        "max_nodes": 17,
    }


def test_the_committed_tables_are_the_pinned_files():
    assert _sha256(DOCS / JSON_FILENAME) == JSON_SHA256
    assert _sha256(DOCS / MARKDOWN_FILENAME) == MARKDOWN_SHA256
    committed = _committed()
    assert report_bytes(committed) == _normalized(DOCS / JSON_FILENAME)
    assert markdown_bytes(committed) == _normalized(DOCS / MARKDOWN_FILENAME)


def test_the_committed_table_is_consistent_and_never_reports_none():
    report = _committed()
    assert report["synthetic"] is True
    assert report["constants"] == {
        "invoice_search_limit": 64,
        "credits_per_invoice_limit": 8,
        "alternative_limit": 2048,
        "node_budget": 2000000,
    }
    assert len(report["cells"]) == 72
    for row in report["cells"]:
        assert sum(row[outcome] for outcome in OUTCOMES) == 20
        assert row["none"] == 0
        assert 1 <= row["median_nodes"] <= row["max_nodes"] <= 2000000
    assert [
        (row["invoices"], row["ledgers"], row["answered"], row["node_budget"], row["alternative_limit"])
        for row in report["by_size"]
    ] == [
        (8, 360, 360, 0, 0),
        (16, 360, 360, 0, 0),
        (32, 360, 239, 66, 55),
        (64, 360, 119, 137, 104),
    ]


def test_the_rows_for_8_and_16_invoices_equal_a_fresh_run():
    committed = [row for row in _committed()["cells"] if row["invoices"] in (8, 16)]
    assert len(committed) == 36
    assert build_report((8, 16), 20)["cells"] == committed


def test_no_time_is_written():
    report = build_report((8,), 2)
    assert sorted(report) == [
        "by_size",
        "cells",
        "constants",
        "format_version",
        "instances_per_cell",
        "paid",
        "shapes",
        "sizes",
        "synthetic",
    ]
    assert sorted(report["cells"][0]) == [
        "alternative_limit",
        "ambiguous",
        "instances",
        "invoices",
        "max_nodes",
        "median_nodes",
        "node_budget",
        "none",
        "paid",
        "shape",
        "unique",
    ]
    again = build_report((8,), 2)
    assert report_bytes(report) == report_bytes(again)
    assert markdown_bytes(report) == markdown_bytes(again)


def test_sizes_outside_the_search_limit_are_refused():
    with pytest.raises(ValueError, match="^size 65 is outside 8 to 64$"):
        build_report((65,), 1)
    with pytest.raises(ValueError, match="^size 7 is outside 8 to 64$"):
        build_report((7,), 1)


def test_command_writes_checks_and_refuses_to_overwrite(tmp_path, capsys):
    common = ["--out-dir", str(tmp_path), "--sizes", "8", "--instances", "2"]
    json_path = (tmp_path / JSON_FILENAME).resolve()
    markdown_path = (tmp_path / MARKDOWN_FILENAME).resolve()

    assert main(["--check", *common]) == EXIT_USAGE
    assert main(["--write", *common]) == EXIT_OK
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted([JSON_FILENAME, MARKDOWN_FILENAME])
    assert main(["--check", *common]) == EXIT_OK
    assert main(["--write", *common]) == EXIT_USAGE
    assert main(["--write", "--force", *common]) == EXIT_OK
    with markdown_path.open("ab") as handle:
        handle.write(b"edited\n")
    assert main(["--check", *common]) == EXIT_DRIFT

    output = capsys.readouterr().out
    assert f"table is missing: {json_path}" in output
    assert f"wrote {json_path}" in output
    assert f"wrote {markdown_path}" in output
    assert f"tables match a fresh run: {tmp_path.resolve()}" in output
    assert f"refusing to overwrite {json_path}; pass --force after review" in output
    assert f"table differs from a fresh run: {markdown_path}" in output
