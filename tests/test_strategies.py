import unittest

from engine import rules
from engine.backtest import run as run_backtest
from engine.history import History, line_features
from engine.popularity import popularity_score
from engine.rng import Rng, seed_from
from engine.strategies import STRATEGY_IDS, generate_lines
from tests.helpers import isolate, synthetic_draws


class StrategyTest(unittest.TestCase):
    def setUp(self):
        isolate()
        self.draws = synthetic_draws(n=150)
        self.h = History()
        for d in self.draws:
            self.h.add(d)

    def test_all_strategies_valid_and_unique(self):
        for smax in (9, 11, 12):
            taken = set()
            for sid in STRATEGY_IDS:
                lines = generate_lines(sid, self.h, Rng(seed_from("t", sid, smax)), smax, 5, taken)
                self.assertEqual(len(lines), 5, sid)
                for ln in lines:
                    self.assertEqual(rules.validate_line(ln["main"], ln["stars"], smax), [], (sid, ln))
                    self.assertEqual(ln["main"], sorted(ln["main"]))
                    self.assertTrue(ln["rationale"])
            self.assertEqual(len(taken), 5 * len(STRATEGY_IDS))

    def test_deterministic(self):
        a = generate_lines("ensemble", self.h, Rng(42), 12, 3)
        b = generate_lines("ensemble", self.h, Rng(42), 12, 3)
        self.assertEqual([x["main"] for x in a], [x["main"] for x in b])

    def test_empty_history(self):
        h = History()
        for sid in STRATEGY_IDS:
            lines = generate_lines(sid, h, Rng(1), 12, 2)
            self.assertEqual(len(lines), 2, sid)

    def test_coverage_disjoint(self):
        lines = generate_lines("coverage", self.h, Rng(5), 12, 10)
        nums = [n for ln in lines for n in ln["main"]]
        self.assertEqual(sorted(nums), list(range(1, 51)))

    def test_profile_respects_constraints(self):
        for ln in generate_lines("profile", self.h, Rng(9), 12, 10):
            f = line_features(ln["main"])
            self.assertIn(f["odd"], (2, 3))
            self.assertLessEqual(f["max_run"], 2)

    def test_popularity(self):
        hi, _ = popularity_score([1, 2, 3, 4, 5], [7, 8])
        lo, _ = popularity_score([9, 23, 34, 41, 48], [3, 11])
        self.assertGreater(hi, 50)
        self.assertLess(lo, 10)

    def test_backtest_has_no_lookahead(self):
        """Backtest results for early draws must not change when later draws are added."""
        r1 = run_backtest(self.draws[:100])
        import json
        from engine import backtest
        with open(backtest.CACHE_PATH) as fh:
            rows_a = json.load(fh)["rows"]
        import os
        os.remove(backtest.CACHE_PATH)
        run_backtest(self.draws)
        with open(backtest.CACHE_PATH) as fh:
            rows_b = json.load(fh)["rows"]
        self.assertEqual(rows_a, rows_b[: len(rows_a)])
        self.assertIn("conclusion", r1)

    def test_backtest_incremental_cache(self):
        run_backtest(self.draws[:120])
        full = run_backtest(self.draws)
        from engine import backtest
        import json, os
        with open(backtest.CACHE_PATH) as fh:
            inc = json.load(fh)["rows"]
        os.remove(backtest.CACHE_PATH)
        run_backtest(self.draws)
        with open(backtest.CACHE_PATH) as fh:
            fresh = json.load(fh)["rows"]
        self.assertEqual(inc, fresh)
        self.assertEqual(full["draws_tested"], len(self.draws) - 52)


if __name__ == "__main__":
    unittest.main()
