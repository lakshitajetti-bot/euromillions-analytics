"""The browser generator (site/js/engine.js) must match the Python engine exactly."""
import json
import os
import shutil
import subprocess
import unittest

from engine import store
from engine.history import History
from engine.popularity import popularity_score
from engine.rng import Rng, seed_from
from engine.strategies import STRATEGY_IDS, generate_lines

HERE = os.path.dirname(os.path.abspath(__file__))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ParityTest(unittest.TestCase):
    def run_case(self, n_hist, label, smax, k):
        db = store.load()
        draws = store.analysis_draws(db)[:n_hist]
        h = History()
        for d in draws:
            h.add(d)
        py = {sid: [[ln["main"], ln["stars"]] for ln in
                    generate_lines(sid, h, Rng(seed_from("parity", sid, label)), smax, k, set())]
              for sid in STRATEGY_IDS}
        out = subprocess.run(["node", os.path.join(HERE, "parity_node.js"), store.DRAWS_PATH, str(n_hist),
                              label, str(smax), str(k)], capture_output=True, text=True, check=True).stdout
        js = json.loads(out)
        r = Rng(seed_from("x", 1))
        self.assertEqual(js["_rng"], [r.random(), r.random(), r.random()])
        self.assertEqual(js["_pop"]["score"], popularity_score([1, 2, 3, 4, 5], [7, 8])[0])
        for sid in STRATEGY_IDS:
            self.assertEqual(js[sid], py[sid], f"strategy {sid} differs between Python and JavaScript")

    def test_full_history(self):
        self.run_case(10 ** 6, "full", 12, 4)

    def test_short_history_old_era(self):
        self.run_case(120, "early", 9, 3)

    def test_mid_history(self):
        self.run_case(900, "mid", 11, 5)


if __name__ == "__main__":
    unittest.main()
