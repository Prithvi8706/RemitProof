from pathlib import Path

import pytest

from app.services.proof_set import build_proof_set
from app.solver.branch_and_bound import STATUS_NODE_BUDGET, SolveResult, solve
from app.solver.problem import build_problem
from app.utils.loaders import load_dataset
from tests.test_solver_search import WORKED, _drawn_problem, _item, _one_group, _problem


REPO_ROOT = Path(__file__).resolve().parents[2]
FIRST = ("CUS_1", ("INV_A", "INV_C"), ())
SECOND = ("CUS_1", ("INV_B", "INV_C", "INV_D"), ())


@pytest.mark.parametrize(
    "budget,status,solutions,nodes",
    [
        (16, "complete", (FIRST, SECOND), 15),
        (15, "complete", (FIRST, SECOND), 15),
        (14, "node_budget", (FIRST, SECOND), 14),
        (12, "node_budget", (FIRST, SECOND), 12),
        (11, "node_budget", (FIRST,), 11),
        (7, "node_budget", (FIRST,), 7),
        (6, "node_budget", (), 6),
        (1, "node_budget", (), 1),
    ],
)
def test_the_worked_example_under_a_budget(budget, status, solutions, nodes):
    assert STATUS_NODE_BUDGET == "node_budget"
    result = solve(_one_group(1000, *WORKED), node_budget=budget)
    assert result == SolveResult(status, solutions, nodes)


@pytest.mark.parametrize(
    "limit,budget,status,count,nodes",
    [
        (2, 12, "solution_limit", 2, 12),
        (2, 11, "node_budget", 1, 11),
        (1, 7, "solution_limit", 1, 7),
        (1, 6, "node_budget", 0, 6),
        (3, 15, "complete", 2, 15),
        (3, 14, "node_budget", 2, 14),
    ],
)
def test_the_limit_and_the_budget_together(limit, budget, status, count, nodes):
    result = solve(_one_group(1000, *WORKED), solution_limit=limit, node_budget=budget)
    assert (result.status, len(result.solutions), result.nodes) == (status, count, nodes)


def test_the_budget_is_one_counter_across_groups():
    problem = _problem(
        1000,
        ("CUS_1", (_item("INV_B", 600), _item("INV_A", 400))),
        ("CUS_2", (_item("INV_D", 1000), _item("INV_C", 600))),
    )
    first = ("CUS_1", ("INV_A", "INV_B"), ())
    second = ("CUS_2", ("INV_D",), ())
    assert solve(problem, node_budget=10) == SolveResult("complete", (first, second), 10)
    assert solve(problem, node_budget=9) == SolveResult("node_budget", (first, second), 9)
    assert solve(problem, node_budget=5) == SolveResult("node_budget", (first,), 5)


def test_a_search_that_cannot_finish_stops_at_the_budget_with_nothing_proven():
    problem = _one_group(205000, *(_item(f"INV_{index:02d}", 10000) for index in range(40)))
    result = solve(problem, node_budget=10000)
    assert result == SolveResult("node_budget", (), 10000)
    assert solve(problem, node_budget=10000) == result


@pytest.mark.parametrize("budget", [0, -1])
def test_a_budget_below_one_is_an_error(budget):
    with pytest.raises(ValueError, match="^node_budget must be at least 1$"):
        solve(_one_group(1000, *WORKED), node_budget=budget)


def test_complete_is_reported_only_when_the_whole_search_fits_the_budget_on_600_drawn_problems():
    stopped = finished = 0
    for seed in range(600):
        problem = _drawn_problem(seed)
        complete = solve(problem)
        for budget in (1, 5, 20, 100, complete.nodes - 1, complete.nodes):
            if budget < 1:
                continue
            result = solve(problem, node_budget=budget)
            if complete.nodes <= budget:
                assert result == complete, (seed, budget)
                finished += 1
            else:
                assert result.status == "node_budget", (seed, budget)
                assert result.nodes == budget, (seed, budget)
                assert set(result.solutions) <= set(complete.solutions), (seed, budget)
                stopped += 1
    print("test 6 totals:", (stopped, finished))
    assert (stopped, finished) == (1902, 1578)


def test_no_legacy_payment_comes_near_a_budget_of_one_million_nodes():
    dataset = load_dataset(REPO_ROOT / "data")
    largest = 0
    for payment in dataset.payments:
        problem = build_problem(build_proof_set(payment, dataset).proof_bundle, 8)
        result = solve(problem, node_budget=1000000)
        assert result.status == "complete", payment.payment_id
        assert result == solve(problem), payment.payment_id
        largest = max(largest, result.nodes)
    print("test 7 largest:", largest)
    assert largest == 62
