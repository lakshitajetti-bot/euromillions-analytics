import datetime as dt
import json
import os
import unittest

from engine import predictions, rules, store
from tests.helpers import isolate, synthetic_draws


class PredictionTest(unittest.TestCase):
    def setUp(self):
        isolate()
        self.draws = synthetic_draws(n=120)

    def test_generate_seal_and_immutability(self):
        target = dt.date.fromisoformat(self.draws[100]["date"])
        b = predictions.generate(self.draws, target, None, None, "test")
        self.assertEqual(b["data_snapshot"]["draws_used"], 100)   # only draws BEFORE the target date
        self.assertEqual(len(b["lines"]), predictions.LINES_PER_STRATEGY * 13 + predictions.PRIMARY_SIZE)
        prim = [l for l in b["lines"] if l["id"] in b["shortlist"]["primary"]]
        mains = [n for l in prim for n in l["main"]]
        stars = [n for l in prim for n in l["stars"]]
        self.assertEqual(len(set(mains)), 25)    # no shared main numbers
        self.assertEqual(len(set(stars)), 10)    # no shared Lucky Stars
        self.assertEqual(len(b["shortlist"]["primary"]), predictions.PRIMARY_SIZE)
        keys = {(tuple(l["main"]), tuple(l["stars"])) for l in b["lines"]}
        self.assertEqual(len(keys), len(b["lines"]))
        with self.assertRaises(FileExistsError):
            predictions.generate(self.draws, target, None, None, "test")
        self.assertTrue(predictions.verify_chain()["ok"])
        # tamper with a sealed batch -> detected
        p = predictions.batch_path(target.isoformat())
        with open(p) as fh:
            data = json.load(fh)
        data["lines"][0]["main"] = [1, 2, 3, 4, 5]
        with open(p, "w") as fh:
            json.dump(data, fh)
        chain = predictions.verify_chain()
        self.assertFalse(chain["ok"])
        self.assertIn("modified", chain["problems"][0])

    def test_chain_links_and_evaluation(self):
        t1 = dt.date.fromisoformat(self.draws[100]["date"])
        t2 = dt.date.fromisoformat(self.draws[101]["date"])
        b1 = predictions.generate(self.draws, t1, None, None, "test")
        b2 = predictions.generate(self.draws, t2, None, None, "test")
        self.assertEqual(b2["prev_hash"], b1["hash"])
        ev = predictions.evaluate_all(self.draws)
        self.assertEqual(set(ev["draws"]), {t1.isoformat(), t2.isoformat()})
        res = self.draws[100]
        for ln in b1["lines"]:
            r = ev["draws"][t1.isoformat()]["lines"][ln["id"]]
            self.assertEqual(r["main_matches"], len(set(ln["main"]) & set(res["main"])))
            self.assertEqual(r["tier"], rules.prize_tier(r["main_matches"], r["star_matches"]))
        s = ev["summary"]["by_strategy"]["_all"]
        self.assertEqual(s["lines"], 2 * len(b1["lines"]))
        # evaluation never modifies the sealed files
        self.assertTrue(predictions.verify_chain()["ok"])

    def test_alternatives_exclude_significantly_worse(self):
        bt = {"strategies": {sid: {"prize": {"z": 0.0}, "significant": False} for sid in
                             ["frequency", "overdue", "odd_even", "low_high", "profile", "pairs", "recency",
                              "monte_carlo", "momentum", "ensemble", "anti_popular", "coverage", "random"]}}
        bt["strategies"]["frequency"] = {"prize": {"z": 9.0}, "significant": True}
        bt["strategies"]["overdue"] = {"prize": {"z": -9.0}, "significant": True}
        target = dt.date.fromisoformat(self.draws[110]["date"])
        b = predictions.generate(self.draws, target, bt, None, "test")
        strategies = {l["id"]: l["strategy"] for l in b["lines"]}
        alts = [strategies[i] for i in b["shortlist"]["alternatives"]]
        self.assertEqual(alts[0], "frequency")
        self.assertNotIn("overdue", alts)
        self.assertTrue(all(strategies[i] == "optimised_shortlist" for i in b["shortlist"]["primary"]))


if __name__ == "__main__":
    unittest.main()
