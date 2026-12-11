import hashlib
import itertools
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models import CandidateBundle, Credit, Customer, Invoice, Payment
from app.services.alternative_finder import find_valid_alternatives
from app.services.proof_set import build_proof_set
from app.solver.branch_and_bound import STATUS_COMPLETE, SolveResult, solve
from app.solver.problem import Group, Item, Option, Problem, build_problem
from app.utils.loaders import load_dataset


REPO_ROOT = Path(__file__).resolve().parents[2]
ACME = Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd")
BOREALIS = Customer(customer_id="CUS_2", legal_name="Borealis Supply Ltd")
DRAWN_AMOUNTS = (100, 200, 300, 400, 500, 700, 1000)


def _item(invoice_id, amount, *credit_options):
    options = [Option(net=amount, credit_ids=())]
    options.extend(Option(net=net, credit_ids=tuple(credit_ids)) for net, credit_ids in credit_options)
    return Item(invoice_id=invoice_id, amount=amount, options=tuple(options))


def _problem(target, *groups):
    return Problem(
        target=target,
        groups=tuple(Group(customer_id=customer_id, items=tuple(items)) for customer_id, items in groups),
    )


def _one_group(target, *items):
    return _problem(target, ("CUS_1", items))


def _brute_force(problem):
    found = []
    for group in problem.groups:
        choices = [[None, *item.options] for item in group.items]
        for pick in itertools.product(*choices):
            taken = [(item, option) for item, option in zip(group.items, pick) if option is not None]
            if not taken:
                continue
            if sum(option.net for _, option in taken) == problem.target:
                found.append(
                    (
                        group.customer_id,
                        tuple(sorted(item.invoice_id for item, _ in taken)),
                        tuple(sorted(credit_id for _, option in taken for credit_id in option.credit_ids)),
                    )
                )
    return tuple(sorted(found))


def _draw(key, low, high):
    return low + int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % (high - low + 1)


def _drawn_problem(seed):
    groups = []
    for g in range(_draw(f"{seed}:groups", 1, 2)):
        items = []
        for i in range(_draw(f"{seed}:{g}:items", 1, 7)):
            key = f"{seed}:{g}:{i}"
            amount = DRAWN_AMOUNTS[_draw(f"{key}:amount", 0, 6)]
            credit_options = [
                (_draw(f"{key}:{o}:net", 0, amount // 100) * 100, (f"CR_{g}{i}{o}",))
                for o in range(_draw(f"{key}:options", 0, 2))
            ]
            items.append(_item(f"INV_{g}{i}", amount, *credit_options))
        items.sort(key=lambda item: (-item.amount, item.invoice_id))
        groups.append((f"CUS_{g + 1}", items))
    target = _draw(f"{seed}:target", 1, 25) * 100
    return _problem(target, *groups)


def _invoice(invoice_id, amount, customer_id="CUS_1", **overrides):
    fields = {
        "invoice_id": invoice_id,
        "customer_id": customer_id,
        "amount": Decimal(amount),
        "currency": "USD",
        "issue_date": date(2026, 6, 16),
        "due_date": date(2026, 7, 16),
        "description": "Services",
    }
    fields.update(overrides)
    return Invoice(**fields)


def _credit(credit_id, invoice_id, amount, customer_id="CUS_1", **overrides):
    fields = {
        "credit_id": credit_id,
        "customer_id": customer_id,
        "invoice_id": invoice_id,
        "amount": Decimal(amount),
        "currency": "USD",
        "reason": "x",
    }
    fields.update(overrides)
    return Credit(**fields)


def _bundle(invoices, credits=(), amount="10000.00"):
    payment = Payment(
        payment_id="PAY_1",
        date=date(2026, 8, 10),
        amount=Decimal(amount),
        currency="USD",
        payer_name="Acme Trading Ltd",
        bank_reference="BNK-1",
    )
    return CandidateBundle(
        payment=payment,
        candidate_customers=[ACME, BOREALIS],
        candidate_invoices=list(invoices),
        candidate_credits=list(credits),
    )


def _enumerated(bundle):
    return tuple(
        (alternative.customer_id, tuple(alternative.invoice_ids), tuple(alternative.credit_ids))
        for alternative in find_valid_alternatives(bundle)
    )


WORKED = (_item("INV_A", 700), _item("INV_B", 500), _item("INV_C", 300), _item("INV_D", 200))


def test_the_worked_example_of_the_contract():
    assert STATUS_COMPLETE == "complete"
    result = solve(_one_group(1000, *WORKED))
    print("test 1 nodes:", result.nodes)
    assert result == SolveResult(
        status="complete",
        solutions=(("CUS_1", ("INV_A", "INV_C"), ()), ("CUS_1", ("INV_B", "INV_C", "INV_D"), ())),
        nodes=15,
    )


@pytest.mark.parametrize(
    "target,solutions,nodes",
    [
        (1700, (("INV_A", "INV_B", "INV_C", "INV_D"),), 9),
        (1701, (), 1),
        (199, (), 9),
        (200, (("INV_D",),), 9),
        (1, (), 9),
        (1500, (("INV_A", "INV_B", "INV_C"),), 9),
        (600, (), 9),
    ],
)
def test_bounds_at_their_edges(target, solutions, nodes):
    result = solve(_one_group(target, *WORKED))
    expected = tuple(("CUS_1", ids, ()) for ids in solutions)
    assert (result.solutions, result.nodes) == (expected, nodes)


def test_amounts_one_minor_unit_apart_are_told_apart():
    items = (_item("INV_B", 100001), _item("INV_A", 100000), _item("INV_C", 99999))
    expected = {
        100001: (("CUS_1", ("INV_B",), ()),),
        100000: (("CUS_1", ("INV_A",), ()),),
        199999: (("CUS_1", ("INV_A", "INV_C"), ()),),
        200000: (("CUS_1", ("INV_B", "INV_C"), ()),),
        200002: (),
    }
    for target, solutions in expected.items():
        assert solve(_one_group(target, *items)).solutions == solutions


def test_one_amount_that_is_the_sum_of_others_gives_both_allocations():
    result = solve(_one_group(1000000, _item("INV_C", 1000000), _item("INV_A", 600000), _item("INV_B", 400000)))
    assert result.solutions == (("CUS_1", ("INV_A", "INV_B"), ()), ("CUS_1", ("INV_C",), ()))


def test_a_credit_equal_to_an_invoice_difference_gives_both_allocations():
    result = solve(_one_group(100000, _item("INV_B", 120000, (100000, ("CR_1",))), _item("INV_A", 100000)))
    assert result.solutions == (("CUS_1", ("INV_A",), ()), ("CUS_1", ("INV_B",), ("CR_1",)))


def test_an_option_with_zero_net_can_join_any_allocation():
    result = solve(_one_group(50000, _item("INV_A", 50000), _item("INV_Z", 10000, (0, ("CR_Z",)))))
    assert result.solutions == (("CUS_1", ("INV_A",), ()), ("CUS_1", ("INV_A", "INV_Z"), ("CR_Z",)))


def test_an_allocation_never_mixes_customers_and_results_are_sorted():
    groups = (
        ("CUS_1", (_item("INV_B", 600), _item("INV_A", 400))),
        ("CUS_2", (_item("INV_D", 1000), _item("INV_C", 600))),
    )
    assert solve(_problem(1000, *groups)).solutions == (
        ("CUS_1", ("INV_A", "INV_B"), ()),
        ("CUS_2", ("INV_D",), ()),
    )
    assert solve(_problem(1200, *groups)).solutions == ()


def test_credit_ids_of_several_items_are_merged_and_sorted():
    result = solve(
        _one_group(
            1000,
            _item("INV_B", 900, (500, ("CR_9",)), (400, ("CR_2", "CR_9"))),
            _item("INV_A", 800, (600, ("CR_5",))),
        )
    )
    assert result.solutions == (("CUS_1", ("INV_A", "INV_B"), ("CR_2", "CR_5", "CR_9")),)


def test_eight_equal_amounts_give_every_combination():
    items = tuple(_item(f"INV_{index}", 250000) for index in range(8))
    result = solve(_one_group(1000000, *items))
    print("test 9 nodes:", result.nodes)
    assert len(result.solutions) == 70
    assert len(set(result.solutions)) == 70
    assert result.nodes == 363
    missed = solve(_one_group(1000001, *items))
    print("test 9 nodes at 1000001:", missed.nodes)
    assert missed == SolveResult(status="complete", solutions=(), nodes=251)


def test_the_empty_problem_and_the_target_precondition():
    assert solve(Problem(target=0, groups=())) == SolveResult("complete", (), 0)
    assert solve(Problem(target=500, groups=())) == SolveResult("complete", (), 0)
    for target in (0, -1):
        with pytest.raises(ValueError, match="^target must be at least 1$"):
            solve(_one_group(target, _item("INV_A", 500)))


def test_solver_equals_a_brute_force_on_600_drawn_problems():
    with_solution = largest = nodes = 0
    for seed in range(600):
        problem = _drawn_problem(seed)
        result = solve(problem)
        assert result.status == "complete"
        assert result.solutions == _brute_force(problem), f"seed {seed}"
        with_solution += 1 if result.solutions else 0
        largest = max(largest, len(result.solutions))
        nodes += result.nodes
    print("test 11 totals:", (with_solution, largest, nodes))
    assert (with_solution, largest, nodes) == (389, 637, 84948)


LEDGERS = (
    ((_invoice("INV_A", "10000.00"), _invoice("INV_B", "7000.00")), ()),
    ((_invoice("INV_A", "9999.99"),), ()),
    ((_invoice("INV_A", "6000.00"), _invoice("INV_B", "4000.00"), _invoice("INV_C", "10000.00")), ()),
    (
        (
            _invoice("INV_010", "10000.00"),
            *(
                _invoice(f"INV_02{index}", amount)
                for index, amount in enumerate(
                    ("9600.00", "9700.00", "9800.00", "9900.00", "10100.00", "10200.00", "10300.00")
                )
            ),
            _invoice("INV_090", "6000.00"),
            _invoice("INV_091", "4000.00"),
        ),
        (),
    ),
    (
        (_invoice("INV_A", "10300.00"), _invoice("INV_B", "10000.00", customer_id="CUS_2")),
        tuple(_credit(f"CR_{index}", "INV_A", "100.00") for index in (1, 2, 3)),
    ),
    (
        (_invoice("INV_A", "12000.00"), _invoice("INV_B", "10000.00"), _invoice("INV_C", "300.00")),
        (
            _credit("CR_1", "INV_A", "2000.00"),
            _credit("CR_2", "INV_C", "300.00"),
            _credit("CR_3", "INV_C", "300.01"),
        ),
    ),
)


def test_solver_equals_the_enumerator_on_hand_built_ledgers():
    counts = []
    for invoices, credits in LEDGERS:
        bundle = _bundle(invoices, credits)
        result = solve(build_problem(bundle, 8))
        assert result.status == "complete"
        assert result.solutions == _enumerated(bundle)
        counts.append(len(result.solutions))
    assert counts == [1, 0, 2, 2, 2, 4]


def test_solver_finds_the_four_credit_allocation_the_enumerator_cannot():
    bundle = _bundle(
        [_invoice("INV_A", "10400.00")],
        [_credit(f"CR_{index}", "INV_A", "100.00") for index in (1, 2, 3, 4)],
    )
    assert find_valid_alternatives(bundle) == []
    assert solve(build_problem(bundle, 8)).solutions == (("CUS_1", ("INV_A",), ("CR_1", "CR_2", "CR_3", "CR_4")),)


def test_solver_equals_the_enumerator_on_the_legacy_corpus():
    dataset = load_dataset(REPO_ROOT / "data")
    counts = {"unique": 0, "ambiguous": 0, "none": 0}
    nodes = 0
    for payment in dataset.payments:
        bundle = build_proof_set(payment, dataset).proof_bundle
        result = solve(build_problem(bundle, 8))
        assert result.status == "complete"
        assert result.solutions == _enumerated(bundle), payment.payment_id
        counts["none" if not result.solutions else "unique" if len(result.solutions) == 1 else "ambiguous"] += 1
        nodes += result.nodes
    print("test 14 nodes:", nodes)
    assert counts == {"unique": 54, "ambiguous": 20, "none": 6}
    assert nodes == 1943
