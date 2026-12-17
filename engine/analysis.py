"""Statistical analysis engine. Produces data/analysis.json for the website.

Every test reports observed values, what pure randomness predicts, a p-value
and - because we run many tests - multiple-comparison adjusted p-values.
A 'finding' is only labelled significant if it survives correction; and even
then a significant *historical* deviation is not evidence of predictability.
"""
from __future__ import annotations

import datetime as dt
import itertools
import json
import math
import os
import random
from math import comb

from . import mathx, rules, store
from .history import line_features

OUT_PATH = os.path.join(store.DATA_DIR, "analysis.json")
WINDOWS = (10, 25, 50, 100, 250)
MC_SEED = 20040213


def _r(x, nd=4):
    return None if x is None or (isinstance(x, float) and x != x) else round(x, nd)


def _adj(test: dict, k: int, m: int) -> dict:
    """Correct a frequency chi-squared for drawing m DISTINCT items from k per draw.

    Without replacement, sum((O-E)^2/E) ~ ((k-m)/(k-1)) * chi2(k-1), so we rescale
    the statistic by (k-1)/(k-m) to recover a correctly calibrated p-value.
    """
    stat = test["stat"] * (k - 1) / (k - m)
    return {"stat": stat, "df": test["df"], "p": mathx.chi2_sf(stat, test["df"])}


# ------------------------------------------------------------------ exact distributions

def exact_sum_distribution():
    """P(sum of 5 distinct numbers from 1..50 = s) by dynamic programming."""
    # ways[k][s]
    ways = [[0] * 300 for _ in range(6)]
    ways[0][0] = 1
    for x in range(1, 51):
        for k in range(5, 0, -1):
            row, prev = ways[k], ways[k - 1]
            for s in range(299, x - 1, -1):
                if prev[s - x]:
                    row[s] += prev[s - x]
    total = comb(50, 5)
    return {s: ways[5][s] / total for s in range(300) if ways[5][s]}


def exact_span_distribution():
    total = comb(50, 5)
    return {s: (50 - s) * comb(s - 1, 3) / total for s in range(4, 50)}


def exact_consecutive_distribution():
    total = comb(50, 5)
    return {j: comb(4, j) * comb(46, 5 - j) / total for j in range(0, 5)}


# ------------------------------------------------------------------ sections

def main_frequency(draws, rng: random.Random, n_sims: int):
    n = len(draws)
    counts = [0] * 51
    for d in draws:
        for x in d["main"]:
            counts[x] += 1
    exp = n * 0.1
    sd = math.sqrt(n * 0.1 * 0.9)
    pvals, rows = [], []
    last_seen = {}
    for i, d in enumerate(draws):
        for x in d["main"]:
            last_seen[x] = i
    for x in range(1, 51):
        z = (counts[x] - exp) / sd
        p = mathx.two_sided_p_from_z(z)
        lo, hi = mathx.wilson_ci(counts[x], n)
        pvals.append(p)
        rows.append({"n": x, "count": counts[x], "expected": _r(exp, 2), "z": _r(z, 3), "p": _r(p),
                     "rate": _r(counts[x] / n), "ci95": [_r(lo), _r(hi)],
                     "draws_since_seen": n - 1 - last_seen.get(x, -1),
                     "windows": {}})
    for row, ph in zip(rows, mathx.holm(pvals)):
        row["p_holm"] = _r(ph)
    gof = _adj(mathx.chi2_gof(counts[1:], [exp] * 50), 50, 5)
    windows = {}
    for w in WINDOWS:
        if n < w:
            continue
        wc = [0] * 51
        for d in draws[-w:]:
            for x in d["main"]:
                wc[x] += 1
        for row in rows:
            row["windows"][str(w)] = wc[row["n"]]
        stat = _adj(mathx.chi2_gof(wc[1:], [w * 0.1] * 50), 50, 5)
        # Monte Carlo p-value (chi-square approximation is poor for small windows)
        ge = 0
        for _ in range(n_sims):
            sc = [0] * 51
            for _d in range(w):
                for x in rng.sample(range(1, 51), 5):
                    sc[x] += 1
            if _adj(mathx.chi2_gof(sc[1:], [w * 0.1] * 50), 50, 5)["stat"] >= stat["stat"]:
                ge += 1
        windows[str(w)] = {"chi2": _r(stat["stat"], 2), "df": stat["df"], "p_mc": _r((ge + 1) / (n_sims + 1)),
                           "hot": sorted(range(1, 51), key=lambda x: (-wc[x], x))[:5],
                           "cold": sorted(range(1, 51), key=lambda x: (wc[x], x))[:5]}
    # Monte Carlo for max |z| (how extreme is the most extreme number?)
    max_abs_z = max(abs(r["z"]) for r in rows)
    chi_ge = maxz_ge = 0
    for _ in range(n_sims):
        sc = [0] * 51
        for _d in range(n):
            for x in rng.sample(range(1, 51), 5):
                sc[x] += 1
        if _adj(mathx.chi2_gof(sc[1:], [exp] * 50), 50, 5)["stat"] >= gof["stat"]:
            chi_ge += 1
        if max(abs((c - exp) / sd) for c in sc[1:]) >= max_abs_z:
            maxz_ge += 1
    by_count = sorted(rows, key=lambda r: (-r["count"], r["n"]))
    # yearly counts (heatmap)
    years = sorted({d["date"][:4] for d in draws})
    yearly = {y: [0] * 51 for y in years}
    ydraws = {y: 0 for y in years}
    for d in draws:
        y = d["date"][:4]
        ydraws[y] += 1
        for x in d["main"]:
            yearly[y][x] += 1
    # cumulative deviation series, sampled
    step = max(1, n // 100)
    series_dates, series = [], {x: [] for x in range(1, 51)}
    run = [0] * 51
    for i, d in enumerate(draws):
        for x in d["main"]:
            run[x] += 1
        if i % step == 0 or i == n - 1:
            series_dates.append(d["date"])
            for x in range(1, 51):
                series[x].append(round(run[x] - (i + 1) * 0.1, 2))
    return {
        "numbers": rows, "expected_per_number": _r(exp, 2),
        "chi2": {"stat": _r(gof["stat"], 2), "df": gof["df"], "p": _r(gof["p"]), "p_mc": _r((chi_ge + 1) / (n_sims + 1))},
        "max_abs_z": {"value": _r(max_abs_z, 3), "p_mc": _r((maxz_ge + 1) / (n_sims + 1))},
        "most_frequent": [r["n"] for r in by_count[:10]], "least_frequent": [r["n"] for r in by_count[-10:]][::-1],
        "windows": windows,
        "yearly": {"years": years, "draws": [ydraws[y] for y in years], "counts": {y: yearly[y][1:] for y in years}},
        "cumulative_deviation": {"dates": series_dates, "series": {str(k): v for k, v in series.items()}},
        "significant_numbers": [r["n"] for r in rows if r["p_holm"] < 0.05],
    }


def star_frequency(draws, rng: random.Random, n_sims: int):
    counts = [0] * 13
    expected = [0.0] * 13
    for d in draws:
        for s in d["stars"]:
            counts[s] += 1
        for s in range(1, d["star_max"] + 1):
            expected[s] += 2.0 / d["star_max"]
    rows, pvals = [], []
    for s in range(1, 13):
        e = expected[s]
        # binomial variance per draw p(1-p) with p = 2/smax summed
        var = sum((2 / d["star_max"]) * (1 - 2 / d["star_max"]) for d in draws if s <= d["star_max"])
        z = (counts[s] - e) / math.sqrt(var) if var > 0 else 0.0
        p = mathx.two_sided_p_from_z(z)
        pvals.append(p)
        rows.append({"n": s, "count": counts[s], "expected": _r(e, 2), "z": _r(z, 3), "p": _r(p),
                     "eligible_draws": sum(1 for d in draws if s <= d["star_max"])})
    for row, ph in zip(rows, mathx.holm(pvals)):
        row["p_holm"] = _r(ph)
    cur = [d for d in draws if d["era"] == rules.CURRENT_ERA.key]
    cc = [0] * 13
    for d in cur:
        for s in d["stars"]:
            cc[s] += 1
    nc = len(cur)
    cur_gof = _adj(mathx.chi2_gof(cc[1:13], [nc * 2 / 12] * 12), 12, 2)
    windows = {}
    for w in WINDOWS:
        if nc >= w:
            wc = [0] * 13
            for d in cur[-w:]:
                for s in d["stars"]:
                    wc[s] += 1
            windows[str(w)] = wc[1:13]
    for row in rows:
        row["current_era_count"] = cc[row["n"]]
        row["windows"] = {w: v[row["n"] - 1] for w, v in windows.items()}
    # Lucky Star pairs (current era: 66 possible pairs)
    pairs = {}
    for d in cur:
        k = tuple(d["stars"])
        pairs[k] = pairs.get(k, 0) + 1
    allp = list(itertools.combinations(range(1, 13), 2))
    pc = [pairs.get(p, 0) for p in allp]
    pexp = nc / 66
    pgof = mathx.chi2_gof(pc, [pexp] * 66)
    ranked = sorted(zip(allp, pc), key=lambda t: (-t[1], t[0]))
    # per-era table
    eras = []
    for era in rules.ERAS:
        ed = [d for d in draws if d["era"] == era.key]
        ec = [0] * 13
        for d in ed:
            for s in d["stars"]:
                ec[s] += 1
        if ed:
            g = _adj(mathx.chi2_gof(ec[1:era.star_max + 1], [len(ed) * 2 / era.star_max] * era.star_max), era.star_max, 2)
            eras.append({"era": era.key, "label": era.label, "draws": len(ed), "counts": ec[1:era.star_max + 1],
                         "chi2": _r(g["stat"], 2), "df": g["df"], "p": _r(g["p"])})
    return {"stars": rows, "current_era": {"draws": nc, "since": rules.CURRENT_ERA.start.isoformat(),
                                           "counts": cc[1:13], "expected": _r(nc * 2 / 12, 2),
                                           "chi2": _r(cur_gof["stat"], 2), "df": cur_gof["df"], "p": _r(cur_gof["p"])},
            "eras": eras,
            "pairs": {"expected": _r(pexp, 2), "chi2": _r(pgof["stat"], 2), "df": pgof["df"], "p": _r(pgof["p"]),
                      "top": [{"pair": list(p), "count": c} for p, c in ranked[:12]],
                      "bottom": [{"pair": list(p), "count": c} for p, c in ranked[-12:]],
                      "all": [{"pair": list(p), "count": c} for p, c in zip(allp, pc)]},
            "significant_stars": [r["n"] for r in rows if r["p_holm"] < 0.05]}


def combinations(draws, rng: random.Random, n_sims: int):
    n = len(draws)
    pair, triple, quad, quint = {}, {}, {}, {}
    full = {}
    for d in draws:
        m = d["main"]
        for c in itertools.combinations(m, 2):
            pair[c] = pair.get(c, 0) + 1
        for c in itertools.combinations(m, 3):
            triple[c] = triple.get(c, 0) + 1
        for c in itertools.combinations(m, 4):
            quad[c] = quad.get(c, 0) + 1
        quint.setdefault(tuple(m), []).append(d["date"])
        full.setdefault((tuple(m), tuple(d["stars"])), []).append(d["date"])
    total = comb(50, 5)
    p_pair = comb(48, 3) / total
    p_tri = comb(47, 2) / total
    p_quad = 46 / total
    exp_pair = n * p_pair
    allpairs = list(itertools.combinations(range(1, 51), 2))
    pc = [pair.get(p, 0) for p in allpairs]
    max_pair, min_pair = max(pc), min(pc)
    ge_max = le_min = 0
    for _ in range(n_sims):
        sp = {}
        for _d in range(n):
            m = sorted(rng.sample(range(1, 51), 5))
            for c in itertools.combinations(m, 2):
                sp[c] = sp.get(c, 0) + 1
        vals = list(sp.values())
        if max(vals) >= max_pair:
            ge_max += 1
        if (len(sp) < 1225 and min_pair == 0) or (len(sp) == 1225 and min(vals) <= min_pair):
            le_min += 1
    ranked_pairs = sorted(zip(allpairs, pc), key=lambda t: (-t[1], t[0]))
    tri_rank = sorted(triple.items(), key=lambda t: (-t[1], t[0]))
    quad_rep = sorted([(k, v) for k, v in quad.items() if v >= 2], key=lambda t: (-t[1], t[0]))

    def occ(N, p):  # expected number of distinct combos seen at least once
        return N * (1 - (1 - p) ** n)

    repeats5 = {k: v for k, v in quint.items() if len(v) > 1}
    repeats_full = {k: v for k, v in full.items() if len(v) > 1}
    return {
        "pairs": {"expected_per_pair": _r(exp_pair, 2), "max": max_pair, "min": min_pair,
                  "p_mc_max": _r((ge_max + 1) / (n_sims + 1)), "p_mc_min": _r((le_min + 1) / (n_sims + 1)),
                  "never_drawn": [list(p) for p, c in ranked_pairs if c == 0],
                  "top": [{"combo": list(p), "count": c} for p, c in ranked_pairs[:25]],
                  "bottom": [{"combo": list(p), "count": c} for p, c in ranked_pairs[-25:]][::-1],
                  "matrix": pc},
        "triples": {"possible": comb(50, 3), "seen": len(triple), "expected_seen": _r(occ(comb(50, 3), p_tri), 1),
                    "expected_per_triple": _r(n * p_tri, 3),
                    "top": [{"combo": list(k), "count": v} for k, v in tri_rank[:20]],
                    "count_distribution": _value_hist(triple.values(), comb(50, 3))},
        "quads": {"possible": comb(50, 4), "seen": len(quad), "expected_seen": _r(occ(comb(50, 4), p_quad), 1),
                  "repeated": [{"combo": list(k), "count": v} for k, v in quad_rep[:30]],
                  "n_repeated": len(quad_rep),
                  "expected_repeated": _r(comb(50, 4) * (1 - (1 - p_quad) ** n - n * p_quad * (1 - p_quad) ** (n - 1)), 2)},
        "quints": {"possible": total, "seen": len(quint),
                   "repeated": [{"combo": list(k), "dates": v} for k, v in repeats5.items()],
                   "expected_repeat_pairs": _r(comb(n, 2) / total, 3)},
        "full_lines": {"possible": rules.jackpot_odds(), "repeated": [{"main": list(k[0]), "stars": list(k[1]), "dates": v}
                                                                   for k, v in repeats_full.items()]},
    }


def _value_hist(values, possible):
    h = {}
    tot = 0
    for v in values:
        h[v] = h.get(v, 0) + 1
        tot += 1
    h[0] = possible - tot
    return {str(k): h[k] for k in sorted(h)}


def distributions(draws, rng: random.Random):
    n = len(draws)
    feats = [line_features(d["main"]) for d in draws]
    out = {}

    def compare(name, observed_counts: dict, expected_probs: dict, label: str, merge=True):
        keys = sorted(set(observed_counts) | set(expected_probs))
        obs = [observed_counts.get(k, 0) for k in keys]
        exp = [n * expected_probs.get(k, 0) for k in keys]
        o2, e2 = mathx.merge_small_bins(obs, exp, 5.0) if merge else (obs, exp)
        g = mathx.chi2_gof(o2, e2)
        out[name] = {"label": label, "keys": keys, "observed": obs, "expected": [_r(e, 2) for e in exp],
                     "chi2": _r(g["stat"], 2), "df": g["df"], "p": _r(g["p"])}

    def counts_of(key):
        c = {}
        for f in feats:
            c[f[key]] = c.get(f[key], 0) + 1
        return c

    compare("odd", counts_of("odd"), {k: mathx.hypergeom_pmf(k, 50, 25, 5) for k in range(6)}, "Odd numbers per draw")
    compare("low", counts_of("low"), {k: mathx.hypergeom_pmf(k, 50, 25, 5) for k in range(6)}, "Low numbers (1-25) per draw")
    compare("primes", counts_of("primes"), {k: mathx.hypergeom_pmf(k, 50, 15, 5) for k in range(6)}, "Primes per draw (15 primes in 1-50)")
    compare("consecutive", counts_of("consecutive_pairs"), exact_consecutive_distribution(), "Consecutive pairs per draw")
    span_exact = exact_span_distribution()
    compare("span", counts_of("span"), span_exact, "Spread (highest - lowest)")
    sum_exact = exact_sum_distribution()
    sc = {}
    se = {}
    for f in feats:
        b = (f["sum"] // 10) * 10
        sc[b] = sc.get(b, 0) + 1
    for s, p in sum_exact.items():
        b = (s // 10) * 10
        se[b] = se.get(b, 0) + p
    compare("sum", sc, se, "Sum of main numbers (bins of 10)")
    sums = [f["sum"] for f in feats]
    th_mean = sum(s * p for s, p in sum_exact.items())
    th_var = sum((s - th_mean) ** 2 * p for s, p in sum_exact.items())
    out["sum"]["mean"] = _r(mathx.mean(sums), 2)
    out["sum"]["theory_mean"] = _r(th_mean, 2)
    out["sum"]["sd"] = _r(math.sqrt(mathx.variance(sums)), 2)
    out["sum"]["theory_sd"] = _r(math.sqrt(th_var), 2)
    z = (mathx.mean(sums) - th_mean) / math.sqrt(th_var / n)
    out["sum"]["mean_z"] = _r(z, 3)
    out["sum"]["mean_p"] = _r(mathx.two_sided_p_from_z(z))
    ss = sorted(sums)
    out["sum"]["quantiles"] = {q: ss[int(float(q) * (n - 1))] for q in ("0.1", "0.25", "0.5", "0.75", "0.9")}
    out["sum"]["series"] = [[d["date"], s] for d, s in zip(draws, sums)][-300:]
    # Simulated references for features without a simple closed form
    sim = [line_features(rng.sample(range(1, 51), 5)) for _ in range(40000)]
    for key, label in (("max_decade", "Most numbers in one band of ten"),
                       ("max_same_last_digit", "Most numbers sharing a last digit"),
                       ("max_run", "Longest run of consecutive numbers")):
        sp = {}
        for f in sim:
            sp[f[key]] = sp.get(f[key], 0) + 1
        compare(key, counts_of(key), {k: v / len(sim) for k, v in sp.items()}, label + " (expected by simulation)")
    # Decade bands
    bands = [0] * 5
    for d in draws:
        for x in d["main"]:
            bands[(x - 1) // 10] += 1
    g = mathx.chi2_gof(bands, [n] * 5)
    out["bands"] = {"label": "Numbers drawn per band", "keys": ["1-10", "11-20", "21-30", "31-40", "41-50"],
                    "observed": bands, "expected": [n] * 5, "chi2": _r(g["stat"], 2), "df": g["df"], "p": _r(g["p"])}
    # Gaps between sorted numbers
    gaps = {}
    sim_gaps = {}
    for f in feats:
        for gp in f["gaps"]:
            gaps[gp] = gaps.get(gp, 0) + 1
    for f in sim:
        for gp in f["gaps"]:
            sim_gaps[gp] = sim_gaps.get(gp, 0) + 1
    keys = sorted(set(gaps) | set(sim_gaps))
    obs = [gaps.get(k, 0) for k in keys]
    exp = [sim_gaps.get(k, 0) / len(sim) * n for k in keys]
    o2, e2 = mathx.merge_small_bins(obs, exp)
    g = mathx.chi2_gof(o2, e2)
    out["gaps"] = {"label": "Gap between adjacent sorted numbers", "keys": keys, "observed": obs,
                   "expected": [_r(e, 2) for e in exp], "chi2": _r(g["stat"], 2), "df": g["df"], "p": _r(g["p"])}
    return out


def temporal(draws):
    out = {}
    tf = [d for d in draws if d["date"] >= rules.TUESDAY_START.isoformat()]
    tue = [d for d in tf if d["weekday"] == "Tue"]
    fri = [d for d in tf if d["weekday"] == "Fri"]
    ct, cf = [0] * 51, [0] * 51
    for d in tue:
        for x in d["main"]:
            ct[x] += 1
    for d in fri:
        for x in d["main"]:
            cf[x] += 1
    test = _adj(mathx.chi2_contingency([ct[1:], cf[1:]]), 50, 5)
    st, sf = [0] * 13, [0] * 13
    cur_t = [d for d in tue if d["era"] == rules.CURRENT_ERA.key]
    cur_f = [d for d in fri if d["era"] == rules.CURRENT_ERA.key]
    for d in cur_t:
        for s in d["stars"]:
            st[s] += 1
    for d in cur_f:
        for s in d["stars"]:
            sf[s] += 1
    stest = _adj(mathx.chi2_contingency([st[1:], sf[1:]]), 12, 2)
    sums_t = [sum(d["main"]) for d in tue]
    sums_f = [sum(d["main"]) for d in fri]
    se = math.sqrt(mathx.variance(sums_t) / len(sums_t) + mathx.variance(sums_f) / len(sums_f)) if tue and fri else float("nan")
    zt = (mathx.mean(sums_t) - mathx.mean(sums_f)) / se if se == se and se > 0 else 0.0
    odd_t = mathx.mean([line_features(d["main"])["odd"] for d in tue]) if tue else None
    odd_f = mathx.mean([line_features(d["main"])["odd"] for d in fri]) if fri else None
    out["tuesday_vs_friday"] = {
        "since": rules.TUESDAY_START.isoformat(), "tuesday_draws": len(tue), "friday_draws": len(fri),
        "main_counts_tuesday": ct[1:], "main_counts_friday": cf[1:],
        "main_chi2": _r(test["stat"], 2), "main_df": test["df"], "main_p": _r(test["p"]),
        "star_counts_tuesday": st[1:], "star_counts_friday": sf[1:], "star_chi2": _r(stest["stat"], 2),
        "star_df": stest["df"], "star_p": _r(stest["p"]),
        "mean_sum_tuesday": _r(mathx.mean(sums_t), 2), "mean_sum_friday": _r(mathx.mean(sums_f), 2),
        "sum_diff_z": _r(zt, 3), "sum_diff_p": _r(mathx.two_sided_p_from_z(zt)),
        "mean_odd_tuesday": _r(odd_t, 3), "mean_odd_friday": _r(odd_f, 3)}
    # Year-by-year homogeneity of main number frequencies
    years = sorted({d["date"][:4] for d in draws})
    table = []
    for y in years:
        c = [0] * 50
        for d in draws:
            if d["date"][:4] == y:
                for x in d["main"]:
                    c[x - 1] += 1
        table.append(c)
    yt = _adj(mathx.chi2_contingency(table), 50, 5)
    out["by_year"] = {"chi2": _r(yt["stat"], 2), "df": yt["df"], "p": _r(yt["p"]), "years": years,
                      "mean_sum": [_r(mathx.mean([sum(d["main"]) for d in draws if d["date"][:4] == y]), 1) for y in years],
                      "draws": [sum(1 for d in draws if d["date"][:4] == y) for y in years]}
    # Rolling chi-square over 100-draw windows (is any period unusually non-uniform?)
    roll = []
    for end in range(100, len(draws) + 1, 10):
        c = [0] * 51
        for d in draws[end - 100: end]:
            for x in d["main"]:
                c[x] += 1
        g = _adj(mathx.chi2_gof(c[1:], [10.0] * 50), 50, 5)
        roll.append([draws[end - 1]["date"], _r(g["stat"], 1), _r(g["p"], 4)])
    out["rolling_chi2_100"] = {"series": roll, "df": 49,
                               "note": "Each point tests the previous 100 draws. Around 5% of points should fall below p=0.05 by chance alone (and neighbouring points overlap)."}
    # Does short-term frequency predict the next period? (hot-number persistence)
    corrs = []
    for w in (25, 50, 100):
        rs = []
        for t in range(w, len(draws) - w + 1, w):
            a = [0] * 51
            b = [0] * 51
            for d in draws[t - w: t]:
                for x in d["main"]:
                    a[x] += 1
            for d in draws[t: t + w]:
                for x in d["main"]:
                    b[x] += 1
            r = mathx.spearman(a[1:], b[1:])
            if r == r:
                rs.append(r)
        if rs:
            m = mathx.mean(rs)
            se = math.sqrt(mathx.variance(rs) / len(rs)) if len(rs) > 1 else float("nan")
            z = m / se if se == se and se > 0 else 0.0
            corrs.append({"window": w, "blocks": len(rs), "mean_spearman": _r(m, 4), "z": _r(z, 3),
                          "p": _r(mathx.two_sided_p_from_z(z))})
    out["hot_number_persistence"] = {"tests": corrs, "note": (
        "Correlation between how often each number appeared in one block of draws and in the NEXT block. "
        "A value near zero means 'hot' numbers do not stay hot, i.e. past frequency does not predict future frequency.")}
    return out


def randomness(draws):
    out = {}
    sums = [sum(d["main"]) for d in draws]
    med = sorted(sums)[len(sums) // 2]
    out["runs_sum_vs_median"] = {k: _r(v, 4) for k, v in mathx.runs_test([1 if s > med else 0 for s in sums if s != med]).items()}
    out["autocorrelation_sum"] = [{"lag": k, "r": _r(mathx.autocorrelation(sums, k), 4),
                                   "z": _r(mathx.autocorrelation(sums, k) * math.sqrt(len(sums)), 3),
                                   "p": _r(mathx.two_sided_p_from_z(mathx.autocorrelation(sums, k) * math.sqrt(len(sums))))}
                                  for k in (1, 2, 3, 4, 5)]
    rep = {}
    for a, b in zip(draws, draws[1:]):
        k = len(set(a["main"]) & set(b["main"]))
        rep[k] = rep.get(k, 0) + 1
    m = len(draws) - 1
    keys = list(range(6))
    obs = [rep.get(k, 0) for k in keys]
    exp = [m * mathx.hypergeom_pmf(k, 50, 5, 5) for k in keys]
    o2, e2 = mathx.merge_small_bins(obs, exp)
    g = mathx.chi2_gof(o2, e2)
    out["repeats_from_previous_draw"] = {"keys": keys, "observed": obs, "expected": [_r(e, 2) for e in exp],
                                         "chi2": _r(g["stat"], 2), "df": g["df"], "p": _r(g["p"]),
                                         "mean": _r(sum(k * o for k, o in zip(keys, obs)) / m, 4), "theory_mean": 0.5}
    # Waiting times (gaps between appearances) for main numbers ~ Geometric(0.1)
    waits = {}
    last = {}
    for i, d in enumerate(draws):
        for x in d["main"]:
            if x in last:
                gp = i - last[x]
                waits[gp] = waits.get(gp, 0) + 1
            last[x] = i
    tot = sum(waits.values())
    maxk = max(waits) if waits else 1
    keys = list(range(1, maxk + 1))
    obs = [waits.get(k, 0) for k in keys]
    exp = [tot * 0.1 * 0.9 ** (k - 1) for k in keys]
    o2, e2 = mathx.merge_small_bins(obs, exp)
    g = mathx.chi2_gof(o2, e2)
    out["waiting_times"] = {"keys": keys[:60], "observed": obs[:60], "expected": [_r(e, 2) for e in exp[:60]],
                            "chi2": _r(g["stat"], 2), "df": g["df"], "p": _r(g["p"]),
                            "mean": _r(sum(k * o for k, o in zip(keys, obs)) / tot, 3), "theory_mean": 10.0,
                            "longest_absence": maxk}
    return out


def findings(a: dict) -> list[dict]:
    """Collect headline tests, apply Benjamini-Hochberg across them and phrase conclusions."""
    tests = []

    def add(area, title, p, detail):
        if p is not None:
            tests.append({"area": area, "title": title, "p": p, "detail": detail})

    mf = a["main_frequency"]
    add("Main numbers", "All-time main-number frequencies are uniform", mf["chi2"]["p_mc"],
        f"Chi-squared = {mf['chi2']['stat']} on {mf['chi2']['df']} df. Most frequent: {mf['most_frequent'][:5]}; least: {mf['least_frequent'][:5]}.")
    add("Main numbers", "Most extreme single number is within chance", mf["max_abs_z"]["p_mc"],
        f"Largest |z| = {mf['max_abs_z']['value']}; Monte Carlo compares this with the most extreme number in simulated fair histories.")
    for w, v in mf["windows"].items():
        add("Main numbers", f"Last {w} draws are uniform", v["p_mc"], f"Hot: {v['hot']}, cold: {v['cold']} (Monte Carlo p-value).")
    sf = a["star_frequency"]
    add("Lucky Stars", "Lucky Stars uniform (current 1-12 era)", sf["current_era"]["p"],
        f"Chi-squared = {sf['current_era']['chi2']} on {sf['current_era']['df']} df over {sf['current_era']['draws']} draws.")
    add("Lucky Stars", "Lucky Star pairs uniform (current era)", sf["pairs"]["p"],
        f"Chi-squared = {sf['pairs']['chi2']} on {sf['pairs']['df']} df.")
    co = a["combinations"]
    add("Combinations", "Most common pair is within chance", co["pairs"]["p_mc_max"],
        f"Most common pair drawn {co['pairs']['max']} times vs {co['pairs']['expected_per_pair']} expected per pair.")
    for k, v in a["distributions"].items():
        add("Distributions", f"{v['label']} matches theory", v.get("p"), f"Chi-squared = {v.get('chi2')} on {v.get('df')} df.")
    t = a["temporal"]
    add("Temporal", "Tuesday and Friday main numbers behave the same", t["tuesday_vs_friday"]["main_p"],
        f"Contingency chi-squared = {t['tuesday_vs_friday']['main_chi2']} on {t['tuesday_vs_friday']['main_df']} df.")
    add("Temporal", "Tuesday and Friday Lucky Stars behave the same", t["tuesday_vs_friday"]["star_p"],
        f"Contingency chi-squared = {t['tuesday_vs_friday']['star_chi2']}.")
    add("Temporal", "Tuesday and Friday sums have equal mean", t["tuesday_vs_friday"]["sum_diff_p"],
        f"Mean sum Tue {t['tuesday_vs_friday']['mean_sum_tuesday']} vs Fri {t['tuesday_vs_friday']['mean_sum_friday']}.")
    add("Temporal", "Number frequencies are stable across years", t["by_year"]["p"],
        f"Contingency chi-squared = {t['by_year']['chi2']} on {t['by_year']['df']} df.")
    for h in t["hot_number_persistence"]["tests"]:
        add("Temporal", f"Hot numbers do not persist ({h['window']}-draw blocks)", h["p"],
            f"Mean correlation between consecutive blocks = {h['mean_spearman']}.")
    r = a["randomness"]
    add("Randomness", "Runs test on draw sums", r["runs_sum_vs_median"]["p"],
        f"{r['runs_sum_vs_median']['runs']} runs vs {r['runs_sum_vs_median']['expected']} expected.")
    for ac in r["autocorrelation_sum"]:
        add("Randomness", f"No lag-{ac['lag']} autocorrelation in sums", ac["p"], f"r = {ac['r']}.")
    add("Randomness", "Repeats from previous draw match theory", r["repeats_from_previous_draw"]["p"],
        f"Mean repeats {r['repeats_from_previous_draw']['mean']} vs 0.5 expected.")
    add("Randomness", "Waiting times between appearances are geometric", r["waiting_times"]["p"],
        f"Mean wait {r['waiting_times']['mean']} draws vs 10 expected.")
    bh = mathx.benjamini_hochberg([x["p"] for x in tests])
    hb = mathx.holm([x["p"] for x in tests])
    for x, q, h in zip(tests, bh, hb):
        x["q_bh"] = _r(q)
        x["p_holm"] = _r(h)
        x["nominal_significant"] = x["p"] < 0.05
        x["significant"] = q < 0.05
        if x["significant"]:
            x["verdict"] = "Deviation survives multiple-comparison correction. Investigate data quality first; a historical deviation is not evidence the next draw is predictable."
        elif x["nominal_significant"]:
            x["verdict"] = "Nominally p<0.05 but NOT significant after correcting for the number of tests run - consistent with chance."
        else:
            x["verdict"] = "Consistent with a fair random draw."
    return tests


def run(draws: list[dict], n_sims: int = 300) -> dict:
    rng = random.Random(MC_SEED)
    a = {"generated_at": store.now_iso(), "n_draws": len(draws),
         "first_draw": draws[0]["date"], "last_draw": draws[-1]["date"],
         "monte_carlo_simulations": n_sims,
         "eras": [{"key": e.key, "label": e.label, "start": e.start.isoformat(),
                   "end": e.end.isoformat() if e.end else None, "draws": sum(1 for d in draws if d["era"] == e.key)}
                  for e in rules.ERAS],
         "weekday_counts": {w: sum(1 for d in draws if d["weekday"] == w) for w in ("Tue", "Fri")}}
    a["main_frequency"] = main_frequency(draws, rng, n_sims)
    a["star_frequency"] = star_frequency(draws, rng, n_sims)
    a["combinations"] = combinations(draws, rng, max(100, n_sims // 3))
    a["distributions"] = distributions(draws, rng)
    a["temporal"] = temporal(draws)
    a["randomness"] = randomness(draws)
    a["findings"] = findings(a)
    a["summary"] = {
        "tests_run": len(a["findings"]),
        "nominal_significant": sum(1 for f in a["findings"] if f["nominal_significant"]),
        "significant_after_correction": sum(1 for f in a["findings"] if f["significant"]),
        "expected_false_positives_at_5pct": round(0.05 * len(a["findings"]), 1),
    }
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        json.dump(a, fh, separators=(",", ":"))
    return a
