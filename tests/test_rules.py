import datetime as dt
import unittest
from math import comb

from engine import rules


class RulesTest(unittest.TestCase):
    def test_eras(self):
        self.assertEqual(rules.star_max_for(dt.date(2004, 2, 13)), 9)
        self.assertEqual(rules.star_max_for(dt.date(2011, 5, 6)), 9)
        self.assertEqual(rules.star_max_for(dt.date(2011, 5, 10)), 11)
        self.assertEqual(rules.star_max_for(dt.date(2016, 9, 23)), 11)
        self.assertEqual(rules.star_max_for(dt.date(2016, 9, 27)), 12)
        with self.assertRaises(ValueError):
            rules.era_for(dt.date(2003, 1, 1))

    def test_draw_days(self):
        self.assertTrue(rules.is_draw_day(dt.date(2004, 2, 13)))     # first draw, Friday
        self.assertFalse(rules.is_draw_day(dt.date(2010, 5, 11)))    # Tuesday before Tuesdays started
        self.assertTrue(rules.is_draw_day(dt.date(2011, 5, 10)))
        self.assertFalse(rules.is_draw_day(dt.date(2026, 12, 17)))   # Thursday

    def test_prize_tiers(self):
        self.assertEqual(len(rules.PRIZE_TIERS), 13)
        self.assertEqual(rules.prize_tier(5, 2), 1)
        self.assertEqual(rules.prize_tier(2, 0), 13)
        self.assertIsNone(rules.prize_tier(1, 1))
        self.assertIsNone(rules.prize_tier(0, 2))
        self.assertEqual(rules.jackpot_odds(), 139_838_160)
        self.assertAlmostEqual(sum(rules.p_main_matches(k) for k in range(6)), 1.0)
        p_any = sum(rules.tier_probabilities().values())
        self.assertAlmostEqual(1 / p_any, 12.97, places=1)  # "1 in 13"
        self.assertAlmostEqual(rules.tier_probabilities()[1], 1 / comb(50, 5) / comb(12, 2))

    def test_next_draw_and_dst(self):
        uk = rules.UK_TZ
        # Monday 09:00 in winter (GMT) and summer (BST): next draw is Tuesday
        self.assertEqual(rules.next_draw_date(dt.datetime(2026, 1, 5, 9, 0, tzinfo=uk)), dt.date(2026, 1, 6))
        self.assertEqual(rules.next_draw_date(dt.datetime(2026, 7, 6, 9, 0, tzinfo=uk)), dt.date(2026, 7, 7))
        # Tuesday before / after the draw
        self.assertEqual(rules.next_draw_date(dt.datetime(2026, 7, 7, 18, 0, tzinfo=uk)), dt.date(2026, 7, 7))
        self.assertEqual(rules.next_draw_date(dt.datetime(2026, 7, 7, 21, 0, tzinfo=uk)), dt.date(2026, 7, 10))
        # UTC 08:00 is 09:00 BST in summer but 08:00 GMT in winter
        summer = dt.datetime(2026, 7, 6, 8, 0, tzinfo=dt.timezone.utc).astimezone(uk)
        winter = dt.datetime(2026, 1, 5, 8, 0, tzinfo=dt.timezone.utc).astimezone(uk)
        self.assertEqual(summer.hour, 9)
        self.assertEqual(winter.hour, 8)

    def test_validate_line(self):
        self.assertEqual(rules.validate_line([1, 2, 3, 4, 5], [1, 12]), [])
        self.assertTrue(rules.validate_line([1, 2, 3, 4, 4], [1, 2]))
        self.assertTrue(rules.validate_line([1, 2, 3, 4, 51], [1, 2]))
        self.assertTrue(rules.validate_line([1, 2, 3, 4, 5], [1, 12], star_max=11))
        self.assertTrue(rules.validate_line([1, 2, 3, 4, 5], [3, 3]))


if __name__ == "__main__":
    unittest.main()
