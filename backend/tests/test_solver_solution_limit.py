from pathlib import Path

import pytest

from app.services.proof_set import build_proof_set
from app.solver.branch_and_bound import STATUS_SOLUTION_LIMIT, SolveResult, solve
from app.solver.problem import build_problem
from app.utils.loaders import load_dataset
from tests.test_solver_search import WORKED, _drawn_problem, _item, _one_group, _problem


REPO_ROOT = Path(__file__).resolve().parents[2]
FIRST = ("CUS_1", ("INV_A", "INV_C"), ())
SECOND = ("CUS_1", ("INV_B", "INV_C", "INV_D"), ())


def test_the_worked_example_stops_at_the_first_and_at_the_second_allocation():
    assert STATUS_SOLUTION_LIMIT == "solution_limit"
    problem = _one_group(1000, *WORKED)
    assert solve(problem, solution_limit=1) == SolveResult("solution_limit", (FIRST,), 7)
    assert solve(problem, solution_limit=2) == SolveResult("solution_limit", (FIRST, SECOND), 12)


def test_a_limit_above_the_number_of_allocations_changes_nothing():
    problem = _one_group(1000, *WORKED)
    expected = SolveResult("complete", (FIRST, SECOND), 15)
    assert solve(problem, solution_limit=3) == expected
    assert solve(problem, solution_limit=None) == expected
    assert solve(problem) == expected


def test_no_allocation_is_complete_under_any_limit():
    assert solve(_one_group(600, *WORKED), solution_limit=1) == SolveResult("complete", (), 9)


def test_the_limit_counts_across_groups_and_stops_the_whole_search():
    problem = _problem(
        1000,
        ("CUS_1", (_item("INV_B", 600), _item("INV_A", 400))),
        ("CUS_2", (_item("INV_D", 1000), _item("INV_C", 600))),
    )
    first = ("CUS_1", ("INV_A", "INV_B"), ())
    second = ("CUS_2", ("INV_D",), ())
    assert solve(problem) == SolveResult("complete", (first, second), 10)
    assert solve(problem, solution_limit=1) == SolveResult("solution_limit", (first,), 3)
    assert solve(problem, solution_limit=2) == SolveResult("solution_limit", (first, second), 9)


def test_a_stopped_result_is_sorted_even_when_found_out_of_order():
    problem = _one_group(1000, _item("INV_Z", 1000), _item("INV_A", 600), _item("INV_B", 400))
    assert solve(problem, solution_limit=2) == SolveResult(
        "solution_limit",
        (("CUS_1", ("INV_A", "INV_B"), ()), ("CUS_1", ("INV_Z",), ())),
        9,
    )


def test_stopping_at_the_second_allocation_is_cheap_on_equal_amounts():
    items = tuple(_item(f"INV_{index}", 250000) for index in range(8))
    result = solve(_one_group(1000000, *items), solution_limit=2)
    assert (result.status, len(result.solutions), result.nodes) == ("solution_limit", 2, 21)


@pytest.mark.parametrize("limit", [0, -1])
def test_a_limit_below_one_is_an_error(limit):
    with pytest.raises(ValueError, match="^solution_limit must be at least 1$"):
        solve(_one_group(1000, *WORKED), solution_limit=limit)


def test_every_limit_from_one_to_five_agrees_with_the_complete_search_on_600_drawn_problems():
    stopped = nodes_at_two = 0
    for seed in range(600):
        problem = _drawn_problem(seed)
        complete = solve(problem)
        for limit in range(1, 6):
            result = solve(problem, solution_limit=limit)
            if len(complete.solutions) >= limit:
                assert result.status == "solution_limit", (seed, limit)
                assert len(result.solutions) == limit, (seed, limit)
                assert set(result.solutions) <= set(complete.solutions), (seed, limit)
                assert list(result.solutions) == sorted(result.solutions), (seed, limit)
                assert result.nodes <= complete.nodes, (seed, limit)
                stopped += 1
            else:
                assert result == complete, (seed, limit)
            if limit == 2:
                nodes_at_two += result.nodes
    print("test 8 totals:", (stopped, nodes_at_two))
    assert (stopped, nodes_at_two) == (1687, 7850)


def test_legacy_statuses_from_a_search_that_stops_at_the_second_allocation():
    dataset = load_dataset(REPO_ROOT / "data")
    counts = {"unique": 0, "ambiguous": 0, "none": 0}
    nodes = 0
    for payment in dataset.payments:
        result = solve(build_problem(build_proof_set(payment, dataset).proof_bundle, 8), solution_limit=2)
        if result.status == "solution_limit":
            assert len(result.solutions) == 2, payment.payment_id
            counts["ambiguous"] += 1
        else:
            assert result.status == "complete"
            assert len(result.solutions) <= 1, payment.payment_id
            counts["unique" if result.solutions else "none"] += 1
        nodes += result.nodes
    print("test 9 nodes:", nodes)
    assert counts == {"unique": 54, "ambiguous": 20, "none": 6}
    assert nodes == 1840
