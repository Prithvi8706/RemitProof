import argparse
import hashlib
import json
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.models import CandidateBundle, Customer, Invoice, Payment  # noqa: E402
from app.services.alternative_finder import find_valid_alternatives  # noqa: E402
from app.services.proof_set import ProofSet  # noqa: E402
from app.services.search import (  # noqa: E402
    ALTERNATIVE_LIMIT,
    CREDITS_PER_INVOICE_LIMIT,
    INVOICE_SEARCH_LIMIT,
    NODE_BUDGET,
    search,
)
from app.solver.branch_and_bound import STATUS_NODE_BUDGET, STATUS_SOLUTION_LIMIT, solve  # noqa: E402
from app.solver.problem import build_problem  # noqa: E402
from app.utils.atomic import atomic_write_bytes  # noqa: E402


REPORT_FORMAT_VERSION = 1
SHAPES = ("distinct", "priced", "recurring")
SIZES = (8, 16, 32, 64)
PAID = (1, 2, 3, 4, 6, 8)
INSTANCES = 20
OUTCOMES = ("unique", "ambiguous", "none", "node_budget", "alternative_limit")
JSON_FILENAME = "solver_scaling.json"
MARKDOWN_FILENAME = "solver_scaling.md"
EXIT_OK = 0
EXIT_DRIFT = 1
EXIT_USAGE = 2

SHAPE_NOTES = {
    "distinct": "every amount drawn to the cent between 50.00 and 20000.00",
    "priced": "every amount a multiple of 25.00 between 25.00 and 5000.00",
    "recurring": "every second invoice repeats one amount; the others are drawn as in distinct",
}


def draw(key: str, low: int, high: int) -> int:
    return low + int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % (high - low + 1)


def amounts_for(shape: str, invoices: int, instance: int) -> List[int]:
    if shape == "distinct":
        return [draw(f"distinct:{instance}:{index}", 5000, 2000000) for index in range(invoices)]
    if shape == "priced":
        return [2500 * draw(f"priced:{instance}:{index}", 1, 200) for index in range(invoices)]
    if shape == "recurring":
        return [
            draw(f"recurring:{instance}:base", 5000, 2000000)
            if index % 2 == 0
            else draw(f"recurring:{instance}:{index}", 5000, 2000000)
            for index in range(invoices)
        ]
    raise ValueError(f"unknown shape {shape}")


def paid_indices(invoices: int, paid: int, instance: int) -> List[int]:
    ordered = sorted(
        range(invoices),
        key=lambda index: hashlib.sha256(
            f"paid:{instance}:{invoices}:{paid}:{index}".encode("utf-8")
        ).hexdigest(),
    )
    return sorted(ordered[:paid])


def _decimal(minor: int) -> Decimal:
    return Decimal(f"{minor // 100}.{minor % 100:02d}")


def ledger(shape: str, invoices: int, paid: int, instance: int) -> ProofSet:
    amounts = amounts_for(shape, invoices, instance)
    payment = Payment(
        payment_id="PAY_1",
        date=date(2026, 8, 10),
        amount=_decimal(sum(amounts[index] for index in paid_indices(invoices, paid, instance))),
        currency="USD",
        payer_name="Acme Trading Ltd",
        bank_reference="BNK-1",
    )
    customer = Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd")
    records = [
        Invoice(
            invoice_id=f"INV_{index:03d}",
            customer_id="CUS_1",
            amount=_decimal(amount),
            currency="USD",
            issue_date=date(2026, 6, 16),
            due_date=date(2026, 7, 16),
            description="Services",
        )
        for index, amount in enumerate(amounts)
    ]
    bundle = CandidateBundle(
        payment=payment,
        candidate_customers=[customer],
        candidate_invoices=records,
    )
    return ProofSet(prompt_bundle=bundle, proof_bundle=bundle, complete=True, incomplete_reasons=())


def measure(proof_set: ProofSet) -> Tuple[str, int]:
    result = solve(
        build_problem(proof_set.proof_bundle, CREDITS_PER_INVOICE_LIMIT),
        solution_limit=ALTERNATIVE_LIMIT + 1,
        node_budget=NODE_BUDGET,
    )
    if result.status == STATUS_NODE_BUDGET:
        return "node_budget", result.nodes
    if result.status == STATUS_SOLUTION_LIMIT:
        return "alternative_limit", result.nodes
    if len(result.solutions) == 0:
        return "none", result.nodes
    if len(result.solutions) == 1:
        return "unique", result.nodes
    return "ambiguous", result.nodes


def cell(shape: str, invoices: int, paid: int, instances: int) -> Dict[str, object]:
    counts = {outcome: 0 for outcome in OUTCOMES}
    nodes = []
    for instance in range(instances):
        outcome, visited = measure(ledger(shape, invoices, paid, instance))
        counts[outcome] += 1
        nodes.append(visited)
    nodes.sort()
    result: Dict[str, object] = {
        "shape": shape,
        "invoices": invoices,
        "paid": paid,
        "instances": instances,
    }
    for outcome in OUTCOMES:
        result[outcome] = counts[outcome]
    result["median_nodes"] = nodes[len(nodes) // 2]
    result["max_nodes"] = nodes[-1]
    return result


def build_report(sizes: Sequence[int] = SIZES, instances: int = INSTANCES) -> Dict[str, object]:
    for size in sizes:
        if size < max(PAID) or size > INVOICE_SEARCH_LIMIT:
            raise ValueError(f"size {size} is outside {max(PAID)} to {INVOICE_SEARCH_LIMIT}")
    cells = [
        cell(shape, size, paid, instances)
        for shape in SHAPES
        for size in sizes
        for paid in PAID
    ]
    by_size = []
    for size in sizes:
        rows = [row for row in cells if row["invoices"] == size]
        by_size.append(
            {
                "invoices": size,
                "ledgers": sum(row["instances"] for row in rows),
                "answered": sum(row["unique"] + row["ambiguous"] + row["none"] for row in rows),
                "node_budget": sum(row["node_budget"] for row in rows),
                "alternative_limit": sum(row["alternative_limit"] for row in rows),
            }
        )
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "synthetic": True,
        "constants": {
            "invoice_search_limit": INVOICE_SEARCH_LIMIT,
            "credits_per_invoice_limit": CREDITS_PER_INVOICE_LIMIT,
            "alternative_limit": ALTERNATIVE_LIMIT,
            "node_budget": NODE_BUDGET,
        },
        "shapes": {shape: SHAPE_NOTES[shape] for shape in SHAPES},
        "sizes": list(sizes),
        "paid": list(PAID),
        "instances_per_cell": instances,
        "by_size": by_size,
        "cells": cells,
    }


def report_bytes(report: Dict[str, object]) -> bytes:
    return (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")


def markdown_bytes(report: Dict[str, object]) -> bytes:
    constants = report["constants"]
    lines = [
        "# Solver scaling on synthetic ledgers",
        "",
        "Generated by `backend/scripts/solver_scaling.py --write`. Do not edit by hand.",
        "",
        "Every ledger here is synthetic: one customer, no credits, and a payment that equals a drawn set of its",
        "invoices. No real ledger of this size exists in the project. The table says how the search behaves as a",
        "ledger grows. It says nothing about how often real customers have such ledgers.",
        "",
        f"Limits in force: {constants['invoice_search_limit']} eligible invoices per customer, "
        f"{constants['alternative_limit']} allocations, {constants['node_budget']} search nodes.",
        "",
        "| Shape | Meaning |",
        "| --- | --- |",
    ]
    for shape, note in report["shapes"].items():
        lines.append(f"| `{shape}` | {note} |")
    lines += [
        "",
        "## By ledger size",
        "",
        "| Invoices | Ledgers | Answered | Unknown: node budget | Unknown: allocation limit |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in report["by_size"]:
        lines.append(
            f"| {row['invoices']} | {row['ledgers']} | {row['answered']} | {row['node_budget']} "
            f"| {row['alternative_limit']} |"
        )
    lines += [
        "",
        "Answered means the search returned `unique`, `ambiguous` or `none`. Unknown goes to human review.",
        "",
        "## By cell",
        "",
        f"{report['instances_per_cell']} ledgers per row. Paid is the number of invoices the payment covers.",
        "",
        "| Shape | Invoices | Paid | Unique | Ambiguous | None | Node budget | Allocation limit "
        "| Median nodes | Max nodes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["cells"]:
        lines.append(
            f"| `{row['shape']}` | {row['invoices']} | {row['paid']} | {row['unique']} | {row['ambiguous']} "
            f"| {row['none']} | {row['node_budget']} | {row['alternative_limit']} | {row['median_nodes']} "
            f"| {row['max_nodes']} |"
        )
    return ("\n".join(lines) + "\n").encode("utf-8")


def print_timings(sizes: Sequence[int], instances: int) -> None:
    print("Wall-clock seconds on this machine. Not written to any file.")
    print("invoices  ledgers  search_total_s  search_worst_s  enumerator_total_s")
    for size in sizes:
        ledgers = [
            ledger(shape, size, paid, instance)
            for shape in SHAPES
            for paid in PAID
            for instance in range(instances)
        ]
        total = 0.0
        worst = 0.0
        enumerator_total = 0.0
        for proof_set in ledgers:
            started = time.perf_counter()
            search(proof_set)
            elapsed = time.perf_counter() - started
            total += elapsed
            worst = max(worst, elapsed)
            if size <= 16:
                started = time.perf_counter()
                find_valid_alternatives(proof_set.proof_bundle)
                enumerator_total += time.perf_counter() - started
        enumerator = f"{enumerator_total:.3f}" if size <= 16 else "not run"
        print(f"{size:>8}  {len(ledgers):>7}  {total:>14.3f}  {worst:>14.3f}  {enumerator:>18}")


def _sizes(text: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in text.split(","))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Write, check or time the solver scaling table.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--timings", action="store_true")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "docs"))
    parser.add_argument("--sizes", type=_sizes, default=SIZES)
    parser.add_argument("--instances", type=int, default=INSTANCES)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    if args.timings:
        print_timings(args.sizes, args.instances)
        return EXIT_OK

    out_dir = Path(args.out_dir).resolve()
    json_path = out_dir / JSON_FILENAME
    markdown_path = out_dir / MARKDOWN_FILENAME

    if args.write:
        for path in (json_path, markdown_path):
            if path.exists() and not args.force:
                print(f"refusing to overwrite {path}; pass --force after review")
                return EXIT_USAGE
        report = build_report(args.sizes, args.instances)
        for path, content in ((json_path, report_bytes(report)), (markdown_path, markdown_bytes(report))):
            atomic_write_bytes(path, content)
            print(f"wrote {path}")
        return EXIT_OK

    for path in (json_path, markdown_path):
        if not path.exists():
            print(f"table is missing: {path}")
            return EXIT_USAGE
    report = build_report(args.sizes, args.instances)
    for path, content in ((json_path, report_bytes(report)), (markdown_path, markdown_bytes(report))):
        if path.read_bytes().replace(b"\r\n", b"\n") != content:
            print(f"table differs from a fresh run: {path}")
            return EXIT_DRIFT
    print(f"tables match a fresh run: {out_dir}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
