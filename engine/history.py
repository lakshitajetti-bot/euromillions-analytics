"""Incremental feature store over past draws.

`History` only ever contains draws strictly before the draw being predicted.
The walk-forward backtest adds one draw at a time *after* predicting it, so
information from the future can never leak into a prediction.

Mirrored exactly in site/js/engine.js (keep both in sync; tests check parity).
"""
from __future__ import annotations

import math

DECAY_HALF_LIFE = 50.0
DECAY = 0.5 ** (1.0 / DECAY_HALF_LIFE)
PRIMES = frozenset({2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47})


def line_features(main: list[int]) -> dict:
    m = sorted(main)
    run, best = 1, 1
    for a, b in zip(m, m[1:]):
        run = run + 1 if b == a + 1 else 1
        best = max(best, run)
    decades = [0] * 5
    for x in m:
        decades[(x - 1) // 10] += 1
    last_digits = [0] * 10
    for x in m:
        last_digits[x % 10] += 1
    return {
        "sum": sum(m),
        "odd": sum(1 for x in m if x % 2),
        "low": sum(1 for x in m if x <= 25),
        "span": m[-1] - m[0],
        "max_run": best,
        "consecutive_pairs": sum(1 for a, b in zip(m, m[1:]) if b == a + 1),
        "primes": sum(1 for x in m if x in PRIMES),
        "max_decade": max(decades),
        "max_same_last_digit": max(last_digits),
        "gaps": [b - a for a, b in zip(m, m[1:])],
    }


class History:
    def __init__(self):
        self.n = 0
        self.draws: list[dict] = []
        self.main_count = [0] * 51
        self.star_count = [0] * 13
        self.star_expected = [0.0] * 13   # era-adjusted expected count
        self.main_last = [-1] * 51        # index of last appearance
        self.star_last = [-1] * 13
        self.main_decay = [0.0] * 51
        self.pair = [[0] * 51 for _ in range(51)]
        self.sum_hist: dict[int, int] = {}
        self.odd_hist = [0] * 6
        self.low_hist = [0] * 6
        self.span_hist: dict[int, int] = {}
        self.sums: list[int] = []
        self.spans: list[int] = []

    def add(self, draw: dict) -> None:
        idx = self.n
        main, stars, smax = draw["main"], draw["stars"], draw["star_max"]
        for i in range(1, 51):
            self.main_decay[i] *= DECAY
        for x in main:
            self.main_count[x] += 1
            self.main_last[x] = idx
            self.main_decay[x] += 1.0
        for a in main:
            for b in main:
                if a != b:
                    self.pair[a][b] += 1
        for s in stars:
            self.star_count[s] += 1
            self.star_last[s] = idx
        for s in range(1, smax + 1):
            self.star_expected[s] += 2.0 / smax
        f = line_features(main)
        self.sum_hist[f["sum"]] = self.sum_hist.get(f["sum"], 0) + 1
        self.span_hist[f["span"]] = self.span_hist.get(f["span"], 0) + 1
        self.odd_hist[f["odd"]] += 1
        self.low_hist[f["low"]] += 1
        self.sums.append(f["sum"])
        self.spans.append(f["span"])
        self.draws.append(draw)
        self.n += 1

    # ---- derived views --------------------------------------------------
    def window_main_counts(self, w: int) -> list[int]:
        c = [0] * 51
        for d in self.draws[-w:]:
            for x in d["main"]:
                c[x] += 1
        return c

    def main_z(self) -> list[float]:
        """Standardised all-time frequency per main number (index 0 unused)."""
        p = 0.1
        e = self.n * p
        sd = math.sqrt(self.n * p * (1 - p)) if self.n else 1.0
        return [0.0] + [((self.main_count[i] - e) / sd) if sd > 0 else 0.0 for i in range(1, 51)]

    def star_z(self, star_max: int) -> list[float]:
        out = [0.0] * 13
        for s in range(1, star_max + 1):
            e = self.star_expected[s]
            out[s] = (self.star_count[s] - e) / math.sqrt(e) if e > 0 else 0.0
        return out

    def main_gap(self, i: int) -> int:
        return self.n - self.main_last[i] if self.main_last[i] >= 0 else self.n + 1

    def star_gap(self, s: int) -> int:
        return self.n - self.star_last[s] if self.star_last[s] >= 0 else self.n + 1


def build_history(draws: list[dict]) -> History:
    h = History()
    for d in draws:
        h.add(d)
    return h
