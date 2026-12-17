import json
import unittest

from engine import pipeline, sources, store
from tests.helpers import isolate, synthetic_draws

NL_SAMPLE = """DrawDate,Ball 1,Ball 2,Ball 3,Ball 4,Ball 5,Lucky Star 1,Lucky Star 2,UK Millionaire Maker,European Millionaire Maker,DrawNumber
15-Dec-2026,50,11,19,25,43,6,2,"ABC12345","",1990
11-Dec-2026,22,25,32,37,39,3,4,"XYZ99999","",1989
"""


class StoreTest(unittest.TestCase):
    def setUp(self):
        isolate()

    def test_merge_dedupe_and_confirm(self):
        db = store.empty_db()
        recs = synthetic_draws(n=20)
        s1 = store.merge(db, recs, "win2day")
        self.assertEqual(s1["added"], 20)
        s2 = store.merge(db, recs, "win2day")
        self.assertEqual(s2["added"], 0)
        self.assertEqual(len(db["draws"]), 20)
        s3 = store.merge(db, [dict(r, sources=["euro-millions.com"]) for r in recs[:5]], "euro-millions.com")
        self.assertEqual(s3["confirmed"], 5)
        self.assertIn("euro-millions.com", db["draws"][0]["sources"])

    def test_invalid_and_duplicate_quarantined(self):
        db = store.empty_db()
        good = store.make_record("2026-12-15", [11, 19, 25, 43, 50], [2, 6], "win2day")
        bad = store.make_record("2026-12-11", [1, 2, 3, 4, 4], [2, 6], "win2day")
        dup = store.make_record("2026-12-11", [11, 19, 25, 43, 50], [2, 6], "win2day")
        old_star = store.make_record("2010-01-01", [1, 2, 3, 4, 5], [1, 11], "win2day")  # 11 not valid in 2010
        s = store.merge(db, [good, bad, dup, old_star], "win2day")
        self.assertEqual(s["added"], 1)
        self.assertEqual(s["quarantined"], 3)
        self.assertEqual(len(db["quarantine"]), 3)

    def test_priority_correction_and_conflict(self):
        db = store.empty_db()
        store.merge(db, [store.make_record("2026-12-15", [1, 19, 25, 43, 50], [2, 6], "win2day")], "win2day")
        # lower priority disagreeing source => conflict, no change
        store.merge(db, [store.make_record("2026-12-15", [2, 19, 25, 43, 50], [2, 6], "euro-millions.com")], "euro-millions.com")
        self.assertEqual(db["draws"][0]["main"][0], 1)
        self.assertEqual(len(db["conflicts"]), 1)
        # official source wins and the change is logged
        recs = sources.parse_national_lottery_csv(NL_SAMPLE)
        s = store.merge(db, recs, "national-lottery")
        self.assertEqual(s["corrected"], 1)
        self.assertEqual(db["draws"][0]["main"], [11, 19, 25, 43, 50])
        self.assertEqual(db["change_log"][0]["previous"]["main"], [1, 19, 25, 43, 50])
        self.assertEqual({r["date"]: r for r in db["draws"]}["2026-12-15"]["draw_number"], 1990)

    def test_nl_parser(self):
        recs = sources.parse_national_lottery_csv(NL_SAMPLE)
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["date"], "2026-12-15")
        self.assertEqual(recs[0]["main"], [11, 19, 25, 43, 50])
        self.assertEqual(recs[0]["stars"], [2, 6])
        self.assertEqual(recs[0]["uk_millionaire_maker"], "ABC12345")

    def test_archive_parser(self):
        text = "date,n1,n2,n3,n4,n5,s1,s2\n2004-02-13,16,29,32,36,41,7,9\nbad,row\n"
        recs = sources.parse_archive_csv(text)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["star_max"], 9)

    def test_gaps(self):
        db = store.empty_db()
        recs = synthetic_draws(n=30)
        removed = recs.pop(10)
        store.merge(db, recs, "win2day")
        g = store.detect_gaps(db)
        self.assertIn(removed["date"], g["missing"])
        self.assertFalse([m for m in g["missing"] if m >= recs[0]["date"] and m != removed["date"]])

    def test_save_and_csv_export(self):
        db = store.empty_db()
        store.merge(db, synthetic_draws(n=5), "win2day")
        store.save(db)
        with open(store.CSV_PATH) as fh:
            lines = fh.read().strip().splitlines()
        self.assertEqual(len(lines), 6)
        self.assertTrue(lines[0].startswith("date,weekday,n1"))
        with open(store.DRAWS_PATH) as fh:
            self.assertEqual(len(json.load(fh)["draws"]), 5)

    def test_corrections_file(self):
        db = store.empty_db()
        recs = synthetic_draws(n=5)
        store.merge(db, recs, "win2day")
        with open(sources.CORRECTIONS_PATH, "w") as fh:
            json.dump({"remove": [{"date": recs[0]["date"], "reason": "test"}],
                       "flag": [{"date": recs[1]["date"], "reason": "suspect test"}]}, fh)
        pipeline.apply_corrections(db, [])
        self.assertEqual(len(db["draws"]), 4)
        self.assertIn("suspect", db["draws"][0]["flags"])
        self.assertEqual(len(store.analysis_draws(db)), 3)


if __name__ == "__main__":
    unittest.main()


class OfficialFeedTest(unittest.TestCase):
    def setUp(self):
        isolate()

    def test_nl_xml(self):
        import os
        with open(os.path.join(os.path.dirname(__file__), "fixtures", "nl_latest.xml")) as fh:
            recs = sources.parse_national_lottery_xml(fh.read())
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual((r["date"], r["main"], r["stars"], r["draw_number"]), ("2026-12-15", [11, 19, 25, 43, 50], [2, 6], 2007))
        self.assertEqual(len(r["prizes"]), 13)
        self.assertEqual(r["prizes"][12]["match"], "2+0")
        self.assertEqual(r["jackpot_winners"], 0)
        self.assertTrue(r["rollover"])
        self.assertAlmostEqual(r["prizes"][2]["uk_prize_each_gbp"], 84722.5)

    def test_em_com_page(self):
        import os
        with open(os.path.join(os.path.dirname(__file__), "fixtures", "em_2014_snippet.html")) as fh:
            recs = sources.parse_em_com_year(fh.read(), 2014)
        self.assertEqual(len(recs), 3)
        self.assertEqual(recs[0]["date"], "2014-12-30")
        self.assertEqual(recs[0]["main"], [6, 18, 39, 44, 50])
        self.assertEqual(recs[0]["stars"], [8, 11])
        self.assertEqual(recs[0]["jackpot"], {"amount": 15000000.0, "currency": "EUR"})
        self.assertFalse(recs[0]["rollover"])

    def test_derive_draw_numbers(self):
        db = store.empty_db()
        recs = synthetic_draws(n=10)
        store.merge(db, recs[:-1], "win2day")
        last = dict(recs[-1], sources=["national-lottery"], draw_number=10)
        store.merge(db, [last], "national-lottery")
        db["draws"].sort(key=lambda r: r["date"])
        self.assertTrue(store.derive_draw_numbers(db))
        self.assertEqual([r["draw_number"] for r in db["draws"]], list(range(1, 11)))
        db2 = store.empty_db()
        store.merge(db2, recs[:-2], "win2day")
        store.merge(db2, [last], "national-lottery")
        db2["draws"].sort(key=lambda r: r["date"])
        self.assertFalse(store.derive_draw_numbers(db2))   # one draw missing -> not complete
