"""Exact bounds, intervals, paired tests and a seeded cluster bootstrap, standard library only."""

import hashlib
import math
from functools import lru_cache
from typing import Callable, List, Optional, Sequence, Tuple


Z_95 = 1.959963984540054
BISECTION_STEPS = 200


def _check(k: int, n: int) -> None:
    if n <= 0:
        raise ValueError("n must be positive")
    if k < 0 or k > n:
        raise ValueError("k must be between 0 and n")


def _log_pmf(i: int, n: int, p: float) -> float:
    return (
        math.lgamma(n + 1)
        - math.lgamma(i + 1)
        - math.lgamma(n - i + 1)
        + i * math.log(p)
        + (n - i) * math.log1p(-p)
    )


def binomial_cdf(k: int, n: int, p: float) -> float:
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    return min(1.0, math.fsum(math.exp(_log_pmf(i, n, p)) for i in range(k + 1)))


def _solve(function: Callable[[float], float], target: float) -> float:
    low = 0.0
    high = 1.0
    for _ in range(BISECTION_STEPS):
        middle = (low + high) / 2.0
        if function(middle) > target:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def upper_bound(k: int, n: int, alpha: float = 0.05) -> float:
    _check(k, n)
    if k == n:
        return 1.0
    return _solve(lambda p: binomial_cdf(k, n, p), alpha)


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> Tuple[float, float]:
    _check(k, n)
    lower = 0.0 if k == 0 else _solve(lambda p: binomial_cdf(k - 1, n, p), 1.0 - alpha / 2.0)
    upper = 1.0 if k == n else _solve(lambda p: binomial_cdf(k, n, p), alpha / 2.0)
    return lower, upper


def wilson(k: int, n: int, z: float = Z_95) -> Tuple[float, float]:
    _check(k, n)
    share = k / n
    denominator = 1.0 + z * z / n
    centre = (share + z * z / (2.0 * n)) / denominator
    half = z * math.sqrt(share * (1.0 - share) / n + z * z / (4.0 * n * n)) / denominator
    lower = 0.0 if k == 0 else max(0.0, centre - half)
    upper = 1.0 if k == n else min(1.0, centre + half)
    return lower, upper


def mcnemar_exact(b: int, c: int) -> float:
    if b < 0 or c < 0:
        raise ValueError("discordant counts must not be negative")
    total = b + c
    if total == 0:
        return 1.0
    tail = sum(math.comb(total, i) for i in range(min(b, c) + 1))
    return min(1.0, 2.0 * tail / float(2 ** total))


def holm(p_values: Sequence[float]) -> List[float]:
    count = len(p_values)
    adjusted = [0.0] * count
    running = 0.0
    order = sorted(range(count), key=lambda index: (p_values[index], index))
    for rank, index in enumerate(order):
        running = max(running, min(1.0, (count - rank) * p_values[index]))
        adjusted[index] = running
    return adjusted


@lru_cache(maxsize=8)
def bootstrap_indices(group_count: int, resamples: int, seed: str) -> Tuple[Tuple[int, ...], ...]:
    rows = []
    for resample in range(resamples):
        row: List[int] = []
        block = 0
        while len(row) < group_count:
            digest = hashlib.sha256(f"{seed}:{resample}:{block}".encode("utf-8")).digest()
            for offset in (0, 8, 16, 24):
                if len(row) < group_count:
                    row.append(int.from_bytes(digest[offset:offset + 8], "big") % group_count)
            block += 1
        rows.append(tuple(row))
    return tuple(rows)


def cluster_bootstrap(
    groups: Sequence[Tuple[int, int]],
    resamples: int = 10000,
    seed: str = "remitbench-bootstrap-v1",
    alpha: float = 0.05,
) -> Optional[Tuple[float, float, int]]:
    if not groups:
        return None
    values = []
    for row in bootstrap_indices(len(groups), resamples, seed):
        numerator = sum(groups[index][0] for index in row)
        denominator = sum(groups[index][1] for index in row)
        if denominator > 0:
            values.append(numerator / denominator)
    if not values:
        return None
    values.sort()
    low = values[int(math.floor((alpha / 2.0) * len(values)))]
    high = values[int(math.ceil((1.0 - alpha / 2.0) * len(values))) - 1]
    return low, high, len(values)
