"""Small, dependency-free statistics toolkit (no numpy/scipy needed).

Implements: regularised incomplete gamma (chi-squared p-values), normal CDF,
Wilson confidence intervals, Holm and Benjamini-Hochberg corrections,
Spearman correlation and simple descriptive helpers.
"""
from __future__ import annotations

import math


def _gammainc_lower_series(a: float, x: float) -> float:
    term = 1.0 / a
    total = term
    n = 1
    while n < 10000:
        term *= x / (a + n)
        total += term
        if abs(term) < abs(total) * 1e-15:
            break
        n += 1
    return total * math.exp(-x + a * math.log(x) - math.lgamma(a))


def _gammainc_upper_cf(a: float, x: float) -> float:
    # Lentz continued fraction for Q(a, x)
    tiny = 1e-300
    b = x + 1.0 - a
    c = 1.0 / tiny
    d = 1.0 / b
    h = d
    for i in range(1, 10000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < tiny:
            d = tiny
        c = b + an / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-15:
            break
    return math.exp(-x + a * math.log(x) - math.lgamma(a)) * h


def gammaincc(a: float, x: float) -> float:
    """Regularised upper incomplete gamma Q(a, x)."""
    if x <= 0:
        return 1.0
    if x < a + 1.0:
        return max(0.0, 1.0 - _gammainc_lower_series(a, x))
    return min(1.0, _gammainc_upper_cf(a, x))


def chi2_sf(stat: float, df: int) -> float:
    """P(X >= stat) for X ~ chi-squared(df)."""
    if df <= 0:
        return float("nan")
    return gammaincc(df / 2.0, stat / 2.0)


def chi2_gof(observed: list[float], expected: list[float], ddof: int = 0, min_expected: float = 0.0):
    """Chi-squared goodness-of-fit. Returns dict(stat, df, p)."""
    pairs = [(o, e) for o, e in zip(observed, expected) if e > min_expected]
    stat = sum((o - e) ** 2 / e for o, e in pairs)
    df = len(pairs) - 1 - ddof
    return {"stat": stat, "df": df, "p": chi2_sf(stat, df)}


def merge_small_bins(observed, expected, min_expected=5.0):
    """Merge adjacent bins so that every expected count >= min_expected."""
    obs_out, exp_out = [], []
    o_acc = e_acc = 0.0
    for o, e in zip(observed, expected):
        o_acc += o
        e_acc += e
        if e_acc >= min_expected:
            obs_out.append(o_acc)
            exp_out.append(e_acc)
            o_acc = e_acc = 0.0
    if e_acc > 0:
        if exp_out:
            obs_out[-1] += o_acc
            exp_out[-1] += e_acc
        else:
            obs_out.append(o_acc)
            exp_out.append(e_acc)
    return obs_out, exp_out


def chi2_contingency(table: list[list[float]]):
    """Chi-squared test of homogeneity/independence for an r x c table."""
    rows = [sum(r) for r in table]
    cols = [sum(c) for c in zip(*table)]
    total = sum(rows)
    stat = 0.0
    used_cols = [j for j, c in enumerate(cols) if c > 0]
    for i, r in enumerate(table):
        for j in used_cols:
            e = rows[i] * cols[j] / total
            if e > 0:
                stat += (r[j] - e) ** 2 / e
    df = (len([r for r in rows if r > 0]) - 1) * (len(used_cols) - 1)
    return {"stat": stat, "df": df, "p": chi2_sf(stat, df)}


def norm_cdf(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def two_sided_p_from_z(z: float) -> float:
    return min(1.0, 2.0 * (1.0 - norm_cdf(abs(z))))


def wilson_ci(successes: float, n: float, z: float = 1.959964):
    if n <= 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def holm(pvalues: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (family-wise error control)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        val = min(1.0, (m - rank) * pvalues[i])
        running = max(running, val)
        adj[i] = running
    return adj


def benjamini_hochberg(pvalues: list[float]) -> list[float]:
    """BH adjusted p-values (false discovery rate control)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i], reverse=True)
    adj = [0.0] * m
    running = 1.0
    for rank_from_top, i in enumerate(order):
        rank = m - rank_from_top
        running = min(running, pvalues[i] * m / rank)
        adj[i] = min(1.0, running)
    return adj


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def variance(xs, ddof=1):
    xs = list(xs)
    if len(xs) <= ddof:
        return float("nan")
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - ddof)


def quantile(sorted_xs, q):
    if not sorted_xs:
        return float("nan")
    pos = (len(sorted_xs) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def _ranks(xs):
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        r = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = r
        i = j + 1
    return ranks


def pearson(xs, ys):
    mx, my = mean(xs), mean(ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return float("nan")
    return sxy / math.sqrt(sxx * syy)


def spearman(xs, ys):
    return pearson(_ranks(xs), _ranks(ys))


def autocorrelation(xs, lag=1):
    return pearson(xs[:-lag], xs[lag:])


def runs_test(binary: list[int]):
    """Wald-Wolfowitz runs test on a 0/1 sequence. Returns dict(runs, expected, z, p)."""
    n1 = sum(1 for b in binary if b)
    n2 = len(binary) - n1
    if n1 == 0 or n2 == 0:
        return {"runs": 1, "expected": 1, "z": 0.0, "p": 1.0}
    runs = 1 + sum(1 for a, b in zip(binary, binary[1:]) if a != b)
    n = n1 + n2
    exp = 2 * n1 * n2 / n + 1
    var = 2 * n1 * n2 * (2 * n1 * n2 - n) / (n * n * (n - 1))
    z = (runs - exp) / math.sqrt(var) if var > 0 else 0.0
    return {"runs": runs, "expected": exp, "z": z, "p": two_sided_p_from_z(z)}


def hypergeom_pmf(k: int, population: int, successes: int, draws: int) -> float:
    if k < 0 or k > draws or k > successes or draws - k > population - successes:
        return 0.0
    return math.comb(successes, k) * math.comb(population - successes, draws - k) / math.comb(population, draws)


def fmt_p(p: float) -> str:
    if p != p:
        return "n/a"
    if p < 0.0001:
        return "<0.0001"
    return f"{p:.4f}"
