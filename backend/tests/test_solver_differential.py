import hashlib
from datetime import date
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from ortools.sat.python import cp_model

from app.models import CandidateBundle, Credit, Customer, Invoice, Payment
from app.services.alternative_finder import find_valid_alternatives
from app.services.proof_set import build_proof_set
from app.solver.branch_and_bound import solve
from app.solver.problem import build_problem
from tests.cpsat_oracle import cpsat_enumerate, cpsat_two_solve, new_solver
from tests.test_search_properties import ledgers, oracle


ACME = Customer(customer_id="CUS_1", legal_name="Acme Trading Ltd")
BOREALIS = Customer(customer_id="CUS_2", legal_name="Borealis Supply Ltd")
CREDIT_LIMIT = 8
LARGE_NODE_BUDGET = 200000
DIFFERENTIAL_SETTINGS = settings(
    max_examples=300,
    derandomize=True,
    database=None,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)


def _draw(key, low, high):
    return low + int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % (high - low + 1)


HARD_AMOUNTS = [_draw(f"hard:{index}", 10 ** 11, 10 ** 12) for index in range(64)]


def _money(cents):
    return Decimal(f"{cents // 100}.{cents % 100:02d}")


def _invoice(invoice_id, cents, customer_id="CUS_1", **overrides):
    fields = {
        "invoice_id": invoice_id,
        "customer_id": customer_id,
        "amount": _money(cents),
        "currency": "USD",
        "issue_date": date(2026, 6, 16),
        "due_date": date(2026, 7, 16),
        "description": "Services",
    }
    fields.update(overrides)
    return Invoice(**fields)


def _credit(credit_id, invoice_id, cents, customer_id="CUS_1", **overrides):
    fields = {
        "credit_id": credit_id,
        "customer_id": customer_id,
        "invoice_id": invoice_id,
        "amount": _money(cents),
        "currency": "USD",
        "reason": "x",
    }
    fields.update(overrides)
    return Credit(**fields)


def _bundle(target_cents, invoices, credits=()):
    payment = Payment(
        payment_id="PAY_1",
        date=date(2026, 8, 10),
        amount=_money(target_cents),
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


def _key(customer_id, invoice_ids, credit_ids=()):
    return (customer_id, frozenset(invoice_ids), frozenset(credit_ids))


def _as_keys(solutions):
    return {_key(customer_id, invoice_ids, credit_ids) for customer_id, invoice_ids, credit_ids in solutions}


def _solver_keys(bundle):
    result = solve(build_problem(bundle, CREDIT_LIMIT))
    assert result.status == "complete"
    assert len(set(result.solutions)) == len(result.solutions)
    return _as_keys(result.solutions)


def _enumerator_keys(bundle):
    return {
        _key(alternative.customer_id, alternative.invoice_ids, alternative.credit_ids)
        for alternative in find_valid_alternatives(bundle)
    }


def _records(bundle):
    return bundle.payment, bundle.candidate_invoices, bundle.candidate_credits


def _brute_keys(bundle):
    return oracle(*_records(bundle))


def _cpsat_keys(bundle):
    complete, keys = cpsat_enumerate(*_records(bundle))
    assert complete
    return keys


def _verdict(count):
    if count == 0:
        return "none"
    return "unique" if count == 1 else "ambiguous"


def _limited_verdict(bundle):
    return _verdict(len(solve(build_problem(bundle, CREDIT_LIMIT), solution_limit=2).solutions))


def _subset_sum(amounts, target):
    model = cp_model.CpModel()
    variables = [model.NewBoolVar(f"pick_{index}") for index in range(len(amounts))]
    model.Add(sum(amount * variable for amount, variable in zip(amounts, variables)) == target)
    model.AddBoolOr(variables)
    return model, variables


class _Count(cp_model.CpSolverSolutionCallback):
    def __init__(self):
        cp_model.CpSolverSolutionCallback.__init__(self)
        self.count = 0

    def on_solution_callback(self):
        self.count += 1


def _large_ledger(seed):
    invoices = []
    credits = []
    cents = {}
    for customer in ("CUS_1", "CUS_2"):
        tag = customer[-1]
        count = _draw(f"large:{seed}:{tag}:count", 17, 20)
        priced = _draw(f"large:{seed}:{tag}:shape", 0, 2) == 0
        ids = []
        for index in range(count):
            key = f"large:{seed}:{tag}:{index}"
            amount = 2500 * _draw(key, 1, 400) if priced else _draw(key, 5000, 2000000)
            invoice_id = f"INV_{tag}{index:02d}"
            invoices.append(_invoice(invoice_id, amount, customer_id=customer))
            cents[invoice_id] = amount
            ids.append(invoice_id)
        ordered = sorted(ids)
        for index in range(_draw(f"large:{seed}:{tag}:credits", 0, 6)):
            key = f"large:{seed}:{tag}:credit:{index}"
            invoice_id = ordered[_draw(key + ":invoice", 0, min(2, count - 1))]
            amount = max(1, cents[invoice_id] * _draw(key + ":share", 1, 60) // 100)
            credits.append(_credit(f"CR_{tag}{index}", invoice_id, amount, customer_id=customer))
    first_ids = [invoice.invoice_id for invoice in invoices if invoice.customer_id == "CUS_1"]
    first_ids.sort(key=lambda invoice_id: hashlib.sha256(f"large:{seed}:paid:{invoice_id}".encode("utf-8")).hexdigest())
    kept = first_ids[: _draw(f"large:{seed}:paid", 1, 5)]
    target = sum(cents[invoice_id] for invoice_id in kept)
    applied = {invoice_id: 0 for invoice_id in kept}
    for credit in credits:
        if credit.invoice_id not in applied:
            continue
        if _draw(f"large:{seed}:apply:{credit.credit_id}", 0, 1) != 1:
            continue
        amount = int(credit.amount * 100)
        if applied[credit.invoice_id] + amount <= cents[credit.invoice_id] and target - amount >= 1:
            applied[credit.invoice_id] += amount
            target -= amount
    return _bundle(target, invoices, credits)


def equal_amounts():
    cases = []
    for count in (6, 9, 12):
        invoices = [_invoice(f"INV_{index:02d}", 250000) for index in range(count)]
        payments = (
            250000,
            250000 * (count // 2),
            250000 * count,
            250000 * (count // 2) + 1,
            250000 * count + 250000,
        )
        for payment in payments:
            cases.append((f"equal {count} pay {payment}", _bundle(payment, invoices)))
        credits = [
            _credit("CR_1", "INV_00", 250000),
            _credit("CR_2", "INV_01", 125000),
            _credit("CR_3", "INV_01", 125000),
        ]
        cases.append((f"equal {count} credits pay 500000", _bundle(500000, invoices, credits)))
    return cases


def sum_of_others():
    amounts = [10000, 10000]
    while len(amounts) < 11:
        amounts.append(sum(amounts))
    cases = []
    for count in (5, 8, 11):
        chosen = amounts[:count]
        invoices = [_invoice(f"INV_{index:02d}", amount) for index, amount in enumerate(chosen)]
        payments = (chosen[-1], chosen[-1] + chosen[0], sum(chosen), amounts[2] + 1)
        for payment in payments:
            cases.append((f"sum {count} pay {payment}", _bundle(payment, invoices)))
    chain = [
        _invoice("INV_A", 600000),
        _invoice("INV_B", 400000),
        _invoice("INV_C", 1000000),
        _invoice("INV_D", 2000000),
    ]
    for payment in (1000000, 2000000):
        cases.append((f"chain pay {payment}", _bundle(payment, chain)))
    return cases


def credits_equal_to_differences():
    base = 100000
    cases = []
    for count in (3, 5, 7):
        invoices = [_invoice("INV_BASE_1", base), _invoice("INV_BASE_2", base)]
        credits = []
        for index in range(count):
            invoices.append(_invoice(f"INV_X{index}", base + 10000 * (index + 1)))
            credits.append(_credit(f"CR_X{index}", f"INV_X{index}", 10000 * (index + 1)))
        for payment in (base, 2 * base, base + 10000, 3 * base + 20000):
            cases.append((f"differences {count} pay {payment}", _bundle(payment, invoices, credits)))
    cases.append(
        (
            "two customers",
            _bundle(
                100000,
                [_invoice("INV_A", 120000), _invoice("INV_B", 100000, customer_id="CUS_2")],
                [_credit("CR_1", "INV_A", 20000)],
            ),
        )
    )
    cases.append(
        (
            "zero net",
            _bundle(100000, [_invoice("INV_A", 100000), _invoice("INV_Z", 30000)], [_credit("CR_Z", "INV_Z", 30000)]),
        )
    )
    return cases


def one_minor_unit_apart():
    base = 100000
    cases = []
    for count in (5, 9):
        invoices = [_invoice(f"INV_{index:02d}", base + index - count // 2) for index in range(count)]
        credits = [_credit("CR_1", "INV_00", 1), _credit("CR_2", "INV_01", 1), _credit("CR_3", "INV_01", 2)]
        for payment in (base, base - 1, base + 1, 2 * base, 2 * base + 1, 3 * base - 2, base * count):
            cases.append((f"apart {count} pay {payment}", _bundle(payment, invoices)))
            cases.append((f"apart {count} pay {payment} credits", _bundle(payment, invoices, credits)))
    return cases


FAMILIES = {
    "credits_equal_to_differences": (credits_equal_to_differences, (14, 145, 11)),
    "equal_amounts": (equal_amounts, (18, 1475, 9)),
    "one_minor_unit_apart": (one_minor_unit_apart, (28, 74, 11)),
    "sum_of_others": (sum_of_others, (14, 19, 8)),
}


def test_cpsat_status_numbers_are_the_ones_this_file_relies_on():
    statuses = (cp_model.UNKNOWN, cp_model.MODEL_INVALID, cp_model.FEASIBLE, cp_model.INFEASIBLE, cp_model.OPTIMAL)
    assert tuple(int(status) for status in statuses) == (0, 1, 2, 3, 4)


def test_cpsat_reports_optimal_for_a_found_solution_and_infeasible_for_none():
    amounts = [700, 500, 300, 200]
    model, variables = _subset_sum(amounts, 1000)
    solver = new_solver()
    assert solver.Solve(model) == cp_model.OPTIMAL
    assert sum(amount for amount, variable in zip(amounts, variables) if solver.Value(variable)) == 1000
    model, _ = _subset_sum(amounts, 600)
    assert new_solver().Solve(model) == cp_model.INFEASIBLE


def _second_status(amounts, target):
    model, variables = _subset_sum(amounts, target)
    solver = new_solver()
    assert solver.Solve(model) == cp_model.OPTIMAL
    model.AddBoolOr([variable if solver.Value(variable) == 0 else variable.Not() for variable in variables])
    return new_solver().Solve(model)


def test_cpsat_second_solve_is_infeasible_exactly_when_the_first_solution_is_the_only_one():
    assert _second_status([700, 500, 300], 1200) == cp_model.INFEASIBLE
    assert _second_status([700, 500, 300, 200], 1000) == cp_model.OPTIMAL


@pytest.mark.parametrize("limit", [0.001, 0.01])
def test_cpsat_cut_off_by_a_limit_is_unknown_even_though_a_solution_exists(limit):
    model, _ = _subset_sum(HARD_AMOUNTS, sum(HARD_AMOUNTS[0::2]))
    assert new_solver(limit).Solve(model) == cp_model.UNKNOWN


def _enumerated_status(amounts, target, limit=None):
    model, _ = _subset_sum(amounts, target)
    solver = new_solver(limit)
    solver.parameters.enumerate_all_solutions = True
    counter = _Count()
    return solver.Solve(model, counter), counter.count


def test_cpsat_enumeration_is_optimal_when_complete_and_feasible_when_cut_off():
    assert _enumerated_status([250000] * 8, 1000000) == (cp_model.OPTIMAL, 70)
    assert _enumerated_status([700, 500, 300, 200], 600) == (cp_model.INFEASIBLE, 0)
    status, count = _enumerated_status([10000] * 30, 150000, 0.001)
    assert status == cp_model.FEASIBLE
    assert 0 < count < 155117520


def test_the_cpsat_oracle_agrees_with_ledgers_worked_by_hand():
    rows = [
        (
            _bundle(50000, [_invoice("INV_A", 50000), _invoice("INV_B", 30000)]),
            {_key("CUS_1", ["INV_A"])},
            "unique",
        ),
        (
            _bundle(50000, [_invoice("INV_A", 50000), _invoice("INV_B", 30000), _invoice("INV_C", 20000)]),
            {_key("CUS_1", ["INV_A"]), _key("CUS_1", ["INV_B", "INV_C"])},
            "ambiguous",
        ),
        (
            _bundle(
                50000,
                [
                    _invoice("INV_A", 60000),
                    _invoice("INV_B", 50000, status="paid"),
                    _invoice("INV_C", 50000, currency="EUR"),
                    _invoice("INV_D", 50000, allocated_payment_id="PAY_0"),
                    _invoice("INV_E", 50000, issue_date=date(2026, 9, 1)),
                ],
                [
                    _credit("CR_1", "INV_A", 10000),
                    _credit("CR_2", "INV_A", 10000, status="invalid"),
                    _credit("CR_3", "INV_A", 10000, consumed_by_payment_id="PAY_0"),
                    _credit("CR_4", "INV_A", 10000, currency="EUR"),
                    _credit("CR_5", "INV_A", 10000, customer_id="CUS_2"),
                    _credit("CR_6", "INV_B", 10000),
                ],
            ),
            {_key("CUS_1", ["INV_A"], ["CR_1"])},
            "unique",
        ),
        (_bundle(50000, [_invoice("INV_A", 40000)]), set(), "none"),
        (
            _bundle(
                20000,
                [_invoice("INV_A", 50000)],
                [
                    _credit("CR_1", "INV_A", 30000),
                    _credit("CR_2", "INV_A", 30000),
                    _credit("CR_3", "INV_A", 50001),
                ],
            ),
            {_key("CUS_1", ["INV_A"], ["CR_1"]), _key("CUS_1", ["INV_A"], ["CR_2"])},
            "ambiguous",
        ),
    ]
    for bundle, keys, verdict in rows:
        assert _cpsat_keys(bundle) == keys
        assert cpsat_two_solve(*_records(bundle)) == verdict


def test_the_two_solve_check_never_calls_a_cut_off_search_unique_or_none():
    invoices = [_invoice(f"INV_{index:02d}", cents) for index, cents in enumerate(HARD_AMOUNTS)]
    bundle = _bundle(sum(HARD_AMOUNTS[0::2]), invoices)
    assert cpsat_two_solve(*_records(bundle), deterministic_limit=0.001) == "unknown"
    assert cpsat_enumerate(*_records(bundle), deterministic_limit=0.001) == (False, set())


@DIFFERENTIAL_SETTINGS
@given(ledgers())
def test_solver_enumerator_brute_force_and_cpsat_agree_on_generated_ledgers(dataset):
    bundle = build_proof_set(dataset.payments[0], dataset).proof_bundle
    expected = _brute_keys(bundle)
    assert _solver_keys(bundle) == expected
    assert _enumerator_keys(bundle) == expected
    assert _cpsat_keys(bundle) == expected
    assert cpsat_two_solve(*_records(bundle)) == _verdict(len(expected))
    assert _limited_verdict(bundle) == _verdict(len(expected))


def test_solver_and_cpsat_agree_on_60_ledgers_beyond_the_enumerators_limits():
    largest_group = most_credits = 0
    counts = {"unique": 0, "ambiguous": 0, "unknown": 0, "full": 0}
    for seed in range(60):
        bundle = _large_ledger(seed)
        problem = build_problem(bundle, CREDIT_LIMIT)
        for group in problem.groups:
            largest_group = max(largest_group, len(group.items))
            for item in group.items:
                for option in item.options:
                    most_credits = max(most_credits, len(option.credit_ids))
        reference = cpsat_two_solve(*_records(bundle))
        assert reference in ("unique", "ambiguous"), seed
        limited = solve(problem, solution_limit=2, node_budget=LARGE_NODE_BUDGET)
        if limited.status == "node_budget":
            assert len(limited.solutions) < 2, seed
            counts["unknown"] += 1
            continue
        assert _verdict(len(limited.solutions)) == reference, seed
        counts[reference] += 1
        full = solve(problem, solution_limit=41, node_budget=LARGE_NODE_BUDGET)
        if full.status == "complete":
            assert _cpsat_keys(bundle) == _as_keys(full.solutions), seed
            counts["full"] += 1
    print("test 9 totals:", (largest_group, most_credits), counts)
    assert (largest_group, most_credits) == (20, 4)
    assert (counts["unique"], counts["ambiguous"], counts["unknown"], counts["full"]) == (38, 22, 0, 52)


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_adversarial_family_all_four_searches_agree(family):
    build, expected_totals = FAMILIES[family]
    cases = allocations = ambiguous = 0
    for label, bundle in build():
        expected = _brute_keys(bundle)
        assert _solver_keys(bundle) == expected, label
        assert _enumerator_keys(bundle) == expected, label
        assert _cpsat_keys(bundle) == expected, label
        assert cpsat_two_solve(*_records(bundle)) == _verdict(len(expected)), label
        assert _limited_verdict(bundle) == _verdict(len(expected)), label
        cases += 1
        allocations += len(expected)
        ambiguous += 1 if len(expected) > 1 else 0
    print(f"test 10 {family}:", (cases, allocations, ambiguous))
    assert (cases, allocations, ambiguous) == expected_totals
