"""Number-selection strategies.

Every strategy is a pure function of (History of PAST draws, seeded RNG,
Lucky Star range). None of them can see the draw being predicted.

The honest null hypothesis: every valid line has exactly the same chance of
matching any future draw, whatever method produced it. The backtest module
tests each strategy against that hypothesis; nothing here assumes a strategy
works.

Mirrored in site/js/engine.js - keep both implementations identical.
"""
from __future__ import annotations

import math

from .history import History, line_features
from .popularity import popularity_score
from .rng import Rng

MAINS = list(range(1, 51))
STRATEGY_VERSION = "1.0.0"  # bump when any algorithm changes (invalidates backtest cache)


def _stars_range(smax):
    return list(range(1, smax + 1))


def _uniform_line(rng: Rng, smax: int):
    return sorted(rng.sample(MAINS, 5)), sorted(rng.sample(_stars_range(smax), 2))


def _star_weights_from_z(h: History, smax: int, scale: float = 1.0):
    z = h.star_z(smax)
    return [math.exp(scale * max(-3.0, min(3.0, z[s]))) for s in range(1, smax + 1)]


# ------------------------------------------------------------------ strategies

def s_frequency(h: History, rng: Rng, smax: int, ctx: dict):
    z = h.main_z()
    w = [math.exp(max(-3.0, min(3.0, z[i]))) for i in MAINS]
    main = rng.weighted_sample(MAINS, w, 5)
    stars = rng.weighted_sample(_stars_range(smax), _star_weights_from_z(h, smax), 2)
    return sorted(main), sorted(stars), (
        "Numbers sampled with weight exp(z), where z is how far each number's all-time "
        "frequency sits above or below its expected value. Frequently drawn numbers are "
        "favoured but not guaranteed (the weighting is randomised).")


def s_overdue(h: History, rng: Rng, smax: int, ctx: dict):
    w = [float(h.main_gap(i)) for i in MAINS]
    main = rng.weighted_sample(MAINS, w, 5)
    sw = [float(h.star_gap(s)) for s in range(1, smax + 1)]
    stars = rng.weighted_sample(_stars_range(smax), sw, 2)
    return sorted(main), sorted(stars), (
        "Numbers weighted by how many draws since they last appeared ('overdue'). "
        "Included to test the gambler's-fallacy belief that absent numbers are 'due'.")


def s_odd_even(h: History, rng: Rng, smax: int, ctx: dict):
    n_odd = 2 if rng.random() < 0.5 else 3
    odds = [x for x in MAINS if x % 2 == 1]
    evens = [x for x in MAINS if x % 2 == 0]
    main = rng.sample(odds, n_odd) + rng.sample(evens, 5 - n_odd)
    so = [s for s in _stars_range(smax) if s % 2 == 1]
    se = [s for s in _stars_range(smax) if s % 2 == 0]
    stars = rng.sample(so, 1) + rng.sample(se, 1)
    return sorted(main), sorted(stars), (
        f"Forced {n_odd} odd / {5 - n_odd} even main numbers - the two most common splits "
        "(about 64% of draws combined) - and one odd + one even Lucky Star.")


def s_low_high(h: History, rng: Rng, smax: int, ctx: dict):
    n_low = 2 if rng.random() < 0.5 else 3
    lows = list(range(1, 26))
    highs = list(range(26, 51))
    main = rng.sample(lows, n_low) + rng.sample(highs, 5 - n_low)
    half = smax // 2
    stars = rng.sample(list(range(1, half + 1)), 1) + rng.sample(list(range(half + 1, smax + 1)), 1)
    return sorted(main), sorted(stars), (
        f"Forced {n_low} low (1-25) / {5 - n_low} high (26-50) numbers, the most common "
        "splits, and one low + one high Lucky Star.")


def _central_bounds(values: list[int], lo_q=0.2, hi_q=0.8):
    s = sorted(values)
    if not s:
        return (0, 10 ** 9)
    return s[int(lo_q * (len(s) - 1))], s[int(hi_q * (len(s) - 1))]


def s_profile(h: History, rng: Rng, smax: int, ctx: dict):
    if "sum_bounds" not in ctx:
        ctx["sum_bounds"] = _central_bounds(h.sums)
        ctx["span_bounds"] = _central_bounds(h.spans)
    slo, shi = ctx["sum_bounds"]
    plo, phi = ctx["span_bounds"]
    main = stars = None
    for _ in range(2000):
        main, stars = _uniform_line(rng, smax)
        f = line_features(main)
        if (slo <= f["sum"] <= shi and plo <= f["span"] <= phi and f["odd"] in (2, 3)
                and f["low"] in (2, 3) and f["max_run"] <= 2 and f["max_decade"] <= 2):
            break
    return main, stars, (
        f"Random line accepted only if it looks like a typical historical draw: sum {slo}-{shi} "
        f"and spread {plo}-{phi} (central 60% of past draws), 2-3 odd, 2-3 low, no run of 3+, "
        "at most 2 numbers in any band of ten.")


def s_pairs(h: History, rng: Rng, smax: int, ctx: dict):
    first = rng.weighted_sample(MAINS, [float(h.main_count[i] + 1) for i in MAINS], 1)[0]
    chosen = [first]
    while len(chosen) < 5:
        cand = [x for x in MAINS if x not in chosen]
        w = []
        for x in cand:
            t = 1.0
            for c in chosen:
                t += h.pair[c][x]
            w.append(t)
        chosen.append(rng.weighted_sample(cand, w, 1)[0])
    stars = rng.weighted_sample(_stars_range(smax), _star_weights_from_z(h, smax, 0.5), 2)
    return sorted(chosen), sorted(stars), (
        f"Seeded with {first}, then each further number chosen in proportion to how often it "
        "has historically been drawn together with the numbers already picked (pair co-occurrence).")


def s_recency(h: History, rng: Rng, smax: int, ctx: dict):
    w = [h.main_decay[i] + 0.05 for i in MAINS]
    main = rng.weighted_sample(MAINS, w, 5)
    sw = [float(h.star_count[s] + 1) for s in range(1, smax + 1)]
    stars = rng.weighted_sample(_stars_range(smax), sw, 2)
    return sorted(main), sorted(stars), (
        "Weighted random selection using exponentially-decayed frequencies (half-life 50 draws), "
        "so recent draws count more than old ones.")


def _typicality(h: History, ctx: dict):
    if "typ" not in ctx:
        n = h.n
        sum_b, span_b = {}, {}
        for s in h.sums:
            sum_b[s // 10] = sum_b.get(s // 10, 0) + 1
        for s in h.spans:
            span_b[s // 5] = span_b.get(s // 5, 0) + 1
        ctx["typ"] = (n, sum_b, span_b)
    return ctx["typ"]


def s_monte_carlo(h: History, rng: Rng, smax: int, ctx: dict):
    n, sum_b, span_b = _typicality(h, ctx)
    best, best_score = None, -1e18
    for _ in range(200):
        main, stars = _uniform_line(rng, smax)
        f = line_features(main)
        score = (math.log((sum_b.get(f["sum"] // 10, 0) + 1) / (n + 30))
                 + math.log((span_b.get(f["span"] // 5, 0) + 1) / (n + 10))
                 + math.log((h.odd_hist[f["odd"]] + 1) / (n + 6))
                 + math.log((h.low_hist[f["low"]] + 1) / (n + 6)))
        if score > best_score:
            best, best_score = (main, stars), score
    return best[0], best[1], (
        "Monte Carlo search: 200 random lines simulated, each scored by how typical its sum, spread, "
        "odd/even and low/high profile is in the historical record; the most typical line is kept.")


def s_random(h: History, rng: Rng, smax: int, ctx: dict):
    main, stars = _uniform_line(rng, smax)
    return main, stars, "Pure uniform random selection (control). Every line equally likely - like a Lucky Dip."


def s_momentum(h: History, rng: Rng, smax: int, ctx: dict):
    w50 = h.window_main_counts(50)
    win = min(50, h.n)
    e = win * 0.1
    sd = math.sqrt(win * 0.1 * 0.9) if win else 1.0
    w = [math.exp(max(-3.0, min(3.0, (w50[i] - e) / sd))) for i in MAINS]
    main = rng.weighted_sample(MAINS, w, 5)
    stars = rng.weighted_sample(_stars_range(smax), _star_weights_from_z(h, smax), 2)
    return sorted(main), sorted(stars), (
        "Favours numbers drawn more often than expected over the last 50 draws ('hot streaks'). "
        "Tests whether short-term trends persist.")


def s_ensemble(h: History, rng: Rng, smax: int, ctx: dict):
    votes = [0] * 51
    svotes = [0] * 13
    members = [s_frequency, s_overdue, s_odd_even, s_low_high, s_profile, s_pairs, s_recency,
               s_monte_carlo, s_momentum]
    for fn in members:
        m, s, _ = fn(h, rng, smax, ctx)
        for x in m:
            votes[x] += 1
        for x in s:
            svotes[x] += 1
    main = rng.weighted_sample(MAINS, [1.0 + 2.0 * votes[i] for i in MAINS], 5)
    stars = rng.weighted_sample(_stars_range(smax), [1.0 + 2.0 * svotes[s] for s in range(1, smax + 1)], 2)
    return sorted(main), sorted(stars), (
        "Ensemble: nine strategies each propose a line; numbers are then drawn in proportion to "
        "how many strategies voted for them.")


def s_anti_popular(h: History, rng: Rng, smax: int, ctx: dict):
    if "past" not in ctx:
        ctx["past"] = {tuple(d["main"]) for d in h.draws}
    last = h.draws[-1]["main"] if h.draws else None
    best, best_score = None, 10 ** 9
    for _ in range(150):
        main, stars = _uniform_line(rng, smax)
        sc, _r = popularity_score(main, stars, ctx["past"], last)
        if sc < best_score:
            best, best_score = (main, stars), sc
        if sc == 0:
            break
    return best[0], best[1], (
        "Random lines screened to avoid patterns other players commonly pick (birthdays, sequences, "
        "repeats of past winners). Same odds of winning; aims to reduce the chance of sharing a prize.")


def coverage_batch(rng: Rng, smax: int, k: int):
    """k lines with no main number repeated across lines (up to 10 lines cover all 50)."""
    perm = rng.sample(MAINS, 50)
    sperm = rng.sample(_stars_range(smax), smax)
    out = []
    for i in range(min(k, 10)):
        main = sorted(perm[5 * i: 5 * i + 5])
        j = i % (smax // 2)
        out.append((main, sorted(sperm[2 * j: 2 * j + 2])))
    return out


STRATEGIES = {
    "frequency": {"fn": s_frequency, "name": "Frequency-weighted", "family": "frequency",
                  "summary": "Favours numbers drawn more often than expected across all history."},
    "overdue": {"fn": s_overdue, "name": "Overdue / cold numbers", "family": "frequency",
                "summary": "Favours numbers that have not appeared for a long time."},
    "odd_even": {"fn": s_odd_even, "name": "Balanced odd/even", "family": "distribution",
                 "summary": "Enforces 2/3 or 3/2 odd-even splits."},
    "low_high": {"fn": s_low_high, "name": "Balanced low/high", "family": "distribution",
                 "summary": "Enforces 2/3 or 3/2 low-high splits."},
    "profile": {"fn": s_profile, "name": "Historical distribution profile", "family": "distribution",
                "summary": "Random lines filtered to match typical historical sum, spread and balance."},
    "pairs": {"fn": s_pairs, "name": "Pair co-occurrence", "family": "combination",
              "summary": "Builds lines from numbers that have historically appeared together."},
    "recency": {"fn": s_recency, "name": "Recency-weighted random", "family": "frequency",
                "summary": "Weighted random with exponentially decayed frequencies."},
    "monte_carlo": {"fn": s_monte_carlo, "name": "Monte Carlo typicality", "family": "simulation",
                    "summary": "Simulates many lines and keeps the most historically typical."},
    "momentum": {"fn": s_momentum, "name": "Short-term momentum", "family": "frequency",
                 "summary": "Favours numbers that are 'hot' over the last 50 draws."},
    "ensemble": {"fn": s_ensemble, "name": "Ensemble vote", "family": "ensemble",
                 "summary": "Combines nine strategies by voting."},
    "anti_popular": {"fn": s_anti_popular, "name": "Anti-popular (jackpot-sharing aware)",
                     "family": "game-theory",
                     "summary": "Avoids numbers patterns that many players choose."},
    "coverage": {"fn": None, "name": "Coverage design (wheel)", "family": "design",
                 "summary": "Lines in a batch share no main numbers, maximising distinct numbers covered."},
    "random": {"fn": s_random, "name": "Pure random (control)", "family": "control",
               "summary": "Uniform random selection - the benchmark every strategy must beat."},
}
STRATEGY_IDS = list(STRATEGIES.keys())


def generate_lines(strategy_id: str, h: History, rng: Rng, smax: int, k: int,
                   taken: set | None = None) -> list[dict]:
    """Generate k distinct lines with one strategy, avoiding lines in `taken`."""
    taken = taken if taken is not None else set()
    out = []
    if strategy_id == "coverage":
        for attempt in range(20):
            batch = coverage_batch(rng, smax, k)
            keys = [(tuple(m), tuple(s)) for m, s in batch]
            if not any(key in taken for key in keys):
                break
        for (m, s), key in zip(batch, keys):
            taken.add(key)
            out.append({"main": m, "stars": s, "rationale": (
                f"Line {len(out) + 1} of a coverage design: the {k} lines share no main numbers, "
                f"so together they cover {5 * min(k, 10)} different numbers. This does not change any line's "
                "odds, but makes it more likely that at least one line matches something.")})
        return out
    fn = STRATEGIES[strategy_id]["fn"]
    ctx: dict = {}
    tries = 0
    while len(out) < k and tries < k * 50:
        tries += 1
        m, s, why = fn(h, rng, smax, ctx)
        key = (tuple(m), tuple(s))
        if key in taken:
            continue
        taken.add(key)
        out.append({"main": list(m), "stars": list(s), "rationale": why})
    return out
