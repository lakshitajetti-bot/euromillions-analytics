"""End-to-end scheduler behaviour with network sources replaced by fixtures."""
import argparse
import datetime as dt
import json
import os
import unittest

from engine import pipeline, predictions, sources, store
from tests.helpers import isolate, synthetic_draws


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.dir = isolate()
        self.draws = synthetic_draws(start=dt.date(2025, 1, 3), n=180)
        self.feed = self.draws  # what the "sources" return
        sources.fetch_national_lottery = lambda: (_ for _ in ()).throw(sources.SourceError("offline in tests"))
        sources.fetch_archive = lambda: ([dict(d, sources=["win2day"]) for d in self.feed], {"test": True})
        sources.fetch_em_com_recent = lambda: (_ for _ in ()).throw(sources.SourceError("offline in tests"))

    @staticmethod
    def uk(day, hh, mm):
        """ISO timestamp for a UK wall-clock time (GMT or BST as appropriate)."""
        from engine.rules import UK_TZ
        return dt.datetime.combine(day, dt.time(hh, mm), tzinfo=UK_TZ).isoformat()

    def run_at(self, iso, mode="auto"):
        args = argparse.Namespace(mode=mode, now=iso, sims=20)
        code = pipeline.run_auto(args)
        with open(pipeline.STATUS_PATH) as fh:
            return code, json.load(fh)

    def last_date(self):
        return self.draws[-1]["date"]

    def test_monday_before_9_no_generation_after_9_generates(self):
        # find the Monday after the last synthetic draw
        d = dt.date.fromisoformat(self.last_date())
        while d.weekday() != 0:
            d += dt.timedelta(days=1)
        code, st = self.run_at(self.uk(d, 8, 30))
        self.assertFalse(os.listdir(predictions.PRED_DIR))
        code, st = self.run_at(self.uk(d, 9, 5))
        files = os.listdir(predictions.PRED_DIR)
        self.assertEqual(files, [f"{d + dt.timedelta(days=1)}.json"])
        self.assertEqual(st["last_generation"]["trigger"], "scheduled")
        # running again does not create or modify anything
        with open(os.path.join(predictions.PRED_DIR, files[0])) as fh:
            before = fh.read()
        self.run_at(self.uk(d, 10, 30))
        with open(os.path.join(predictions.PRED_DIR, files[0])) as fh:
            self.assertEqual(before, fh.read())

    def test_results_then_evaluation(self):
        hold = self.draws[-1]
        self.feed = self.draws[:-1]
        target = dt.date.fromisoformat(hold["date"])
        gen_day = target - dt.timedelta(days=1)
        self.run_at(self.uk(gen_day, 9, 30))
        self.assertTrue(os.path.exists(predictions.batch_path(target.isoformat())))
        # result arrives
        self.feed = self.draws
        code, st = self.run_at(self.uk(target, 22, 30))
        with open(predictions.EVAL_PATH) as fh:
            ev = json.load(fh)
        self.assertIn(target.isoformat(), ev["draws"])
        self.assertTrue(st["ledger"]["ok"])

    def test_missing_results_flagged(self):
        self.feed = self.draws[:-1]
        late = dt.date.fromisoformat(self.draws[-1]["date"]) + dt.timedelta(days=3)
        code, st = self.run_at(f"{late}T12:00:00+00:00")
        self.assertEqual(code, 1)
        self.assertEqual(st["automation_status"], "attention")
        self.assertTrue(any("results missing" in e for e in st["open_errors"]))

    def test_all_sources_down_uses_stored_data(self):
        self.run_at(f"{self.last_date()}T23:00:00+00:00")
        sources.fetch_archive = lambda: (_ for _ in ()).throw(sources.SourceError("down"))
        code, st = self.run_at(f"{self.last_date()}T23:30:00+00:00")
        self.assertEqual(code, 1)
        self.assertEqual(len(store.load()["draws"]), len(self.draws))
        self.assertTrue(any("all data sources failed" in e for e in st["open_errors"]))

    def test_catch_up_on_draw_day(self):
        d = dt.date.fromisoformat(self.last_date()) + dt.timedelta(days=1)
        while d.weekday() != 1:
            d += dt.timedelta(days=1)
        self.run_at(self.uk(d, 7, 30))
        with open(predictions.batch_path(d.isoformat())) as fh:
            self.assertTrue(json.load(fh)["trigger"].startswith("catch-up"))


if __name__ == "__main__":
    unittest.main()
