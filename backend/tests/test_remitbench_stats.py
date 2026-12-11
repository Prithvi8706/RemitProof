import pytest

import remitbench.stats
from remitbench.stats import (
    binomial_cdf,
    bootstrap_indices,
    clopper_pearson,
    cluster_bootstrap,
    holm,
    mcnemar_exact,
    upper_bound,
    wilson,
)


CLOSE = dict(abs=1e-9)


@pytest.mark.parametrize(("k", "n"), [(0, 9), (0, 12), (0, 18), (0, 299), (5, 5)])
def test_one_sided_upper_bound_matches_the_closed_form(k, n):
    if k == n:
        assert upper_bound(k, n) == 1.0
    else:
        assert upper_bound(k, n) == pytest.approx(1 - 0.05 ** (1 / n), **CLOSE)


def test_upper_bound_reference_values_from_the_audit():
    assert round(upper_bound(0, 9), 4) == 0.2831
    assert round(upper_bound(0, 299), 4) == 0.0100
    assert round(upper_bound(0, 12), 4) == 0.2209
    assert round(upper_bound(1, 10), 4) == 0.3942
    bound = upper_bound(1, 10)
    tail = (1 - bound) ** 10 + 10 * bound * (1 - bound) ** 9
    assert tail == pytest.approx(0.05, abs=1e-12)
    assert upper_bound(0, 9, alpha=0.01) == pytest.approx(1 - 0.01 ** (1 / 9), **CLOSE)


@pytest.mark.parametrize(
    ("k", "n", "expected"),
    [
        (0, 9, (0.0, 1 - 0.025 ** (1 / 9))),
        (18, 18, (0.025 ** (1 / 18), 1.0)),
        (9, 18, (0.2601905829, 0.7398094171)),
        (1, 10, (0.0025285785, 0.4450161170)),
    ],
)
def test_clopper_pearson(k, n, expected):
    low, high = clopper_pearson(k, n)
    assert low == pytest.approx(expected[0], abs=1e-8)
    assert high == pytest.approx(expected[1], abs=1e-8)


def test_clopper_pearson_bounds_have_the_stated_tail_probability():
    low, high = clopper_pearson(7, 40)
    assert binomial_cdf(7, 40, high) == pytest.approx(0.025, **CLOSE)
    assert 1 - binomial_cdf(6, 40, low) == pytest.approx(0.025, **CLOSE)
    assert low < 7 / 40 < high


@pytest.mark.parametrize(
    ("k", "n", "expected"),
    [
        (9, 18, (0.2903102151, 0.7096897849)),
        (12, 18, (0.4374946730, 0.8372122525)),
        (0, 10, (0.0, 0.2775327999)),
        (10, 10, (0.7224672001, 1.0)),
    ],
)
def test_wilson(k, n, expected):
    low, high = wilson(k, n)
    assert low == pytest.approx(expected[0], abs=1e-8)
    assert high == pytest.approx(expected[1], abs=1e-8)
    assert 0.0 <= low <= high <= 1.0
    assert wilson(0, 10)[0] == 0.0
    assert wilson(10, 10)[1] == 1.0


@pytest.mark.parametrize("function", [upper_bound, clopper_pearson, wilson])
@pytest.mark.parametrize(("k", "n"), [(0, 0), (1, 0), (-1, 5), (6, 5)])
def test_invalid_counts_are_rejected(function, k, n):
    with pytest.raises(ValueError):
        function(k, n)


def test_binomial_cdf_edges_and_a_hand_value():
    assert binomial_cdf(2, 10, 0.3) == pytest.approx(0.3827827864, **CLOSE)
    assert binomial_cdf(-1, 5, 0.5) == 0.0
    assert binomial_cdf(5, 5, 0.5) == 1.0
    assert binomial_cdf(0, 5, 0.0) == 1.0
    assert binomial_cdf(4, 5, 1.0) == 0.0
    value = binomial_cdf(3, 2000, 0.5)
    assert value < 1e-300 or value == 0.0


@pytest.mark.parametrize(
    ("b", "c", "expected"),
    [(1, 5, 14 / 64), (5, 1, 14 / 64), (0, 6, 2 / 64), (3, 3, 1.0), (0, 0, 1.0), (10, 2, 158 / 4096)],
)
def test_mcnemar_exact(b, c, expected):
    assert mcnemar_exact(b, c) == pytest.approx(expected, abs=1e-12)


def test_mcnemar_rejects_negative_counts():
    with pytest.raises(ValueError):
        mcnemar_exact(-1, 2)


def test_holm_adjusts_in_input_order_and_is_monotone():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.5, 0.01]) == pytest.approx([0.5, 0.02])
    assert holm([0.02, 0.02, 0.02]) == pytest.approx([0.06, 0.06, 0.06])
    assert holm([0.6, 0.7]) == pytest.approx([1.0, 1.0])
    assert holm([]) == []
    assert holm([0.04]) == pytest.approx([0.04])


def test_bootstrap_indices_are_pinned_and_do_not_use_the_random_module():
    assert bootstrap_indices(5, 2, "t") == ((4, 2, 4, 3, 1), (1, 2, 3, 3, 0))
    assert bootstrap_indices(3, 1, "remitbench-bootstrap-v1") == ((2, 0, 0),)
    rows = bootstrap_indices(7, 300, "t")
    assert len(rows) == 300
    assert all(len(row) == 7 and all(value in range(7) for value in row) for row in rows)
    assert {value for row in rows for value in row} == set(range(7))
    assert "random" not in vars(remitbench.stats)


def test_cluster_bootstrap_is_reproducible_and_pinned():
    groups = [(1, 4), (0, 3), (2, 5), (0, 6), (1, 2)]
    first = cluster_bootstrap(groups, 2000, "t")
    assert cluster_bootstrap(groups, 2000, "t") == first
    low, high, kept = first
    assert kept == 2000
    assert low == pytest.approx(1 / 23, **CLOSE)
    assert high == pytest.approx(7 / 18, **CLOSE)
    assert cluster_bootstrap(groups, 2000, "other") != first

    sixty = [((i * 7) % 3, 6 + i % 5) for i in range(60)]
    low, high, kept = cluster_bootstrap(sixty)
    assert kept == 10000
    assert low == pytest.approx(0.0985626283, **CLOSE)
    assert high == pytest.approx(0.1517671518, **CLOSE)
    estimate = sum(group[0] for group in sixty) / sum(group[1] for group in sixty)
    assert low < estimate < high


def test_cluster_bootstrap_edge_cases():
    assert cluster_bootstrap([], 50, "t") is None
    assert cluster_bootstrap([(0, 0), (0, 0)], 50, "t") is None
    assert cluster_bootstrap([(0, 4), (0, 6)], 50, "t") == (0.0, 0.0, 50)
    low, high, kept = cluster_bootstrap([(1, 1), (0, 0)], 400, "t")
    assert (low, high) == (1.0, 1.0)
    assert 0 < kept < 400
    assert cluster_bootstrap([(3, 3)], 10, "t")[0] == 1.0
