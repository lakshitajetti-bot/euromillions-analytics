import random
import unittest

from engine import mathx


class MathTest(unittest.TestCase):
    def test_chi2_sf_known_values(self):
        self.assertAlmostEqual(mathx.chi2_sf(3.841459, 1), 0.05, places=5)
        self.assertAlmostEqual(mathx.chi2_sf(18.307038, 10), 0.05, places=5)
        self.assertAlmostEqual(mathx.chi2_sf(66.338649, 49), 0.05, places=4)
        self.assertAlmostEqual(mathx.chi2_sf(0.0, 5), 1.0)
        self.assertLess(mathx.chi2_sf(500, 10), 1e-50)

    def test_normal(self):
        self.assertAlmostEqual(mathx.two_sided_p_from_z(1.959964), 0.05, places=5)
        self.assertAlmostEqual(mathx.norm_cdf(0), 0.5)

    def test_corrections(self):
        p = [0.01, 0.04, 0.03, 0.5]
        self.assertEqual([round(x, 4) for x in mathx.holm(p)], [0.04, 0.09, 0.09, 0.5])
        bh = mathx.benjamini_hochberg(p)
        self.assertAlmostEqual(bh[0], 0.04)
        self.assertAlmostEqual(bh[1], 0.0533333, places=5)
        self.assertAlmostEqual(bh[3], 0.5)

    def test_wilson(self):
        lo, hi = mathx.wilson_ci(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)

    def test_spearman_and_runs(self):
        self.assertAlmostEqual(mathx.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(mathx.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        r = random.Random(3)
        seq = [r.randint(0, 1) for _ in range(2000)]
        self.assertGreater(mathx.runs_test(seq)["p"], 0.001)
        self.assertLess(mathx.runs_test([0, 1] * 500)["p"], 1e-6)

    def test_hypergeom(self):
        self.assertAlmostEqual(sum(mathx.hypergeom_pmf(k, 50, 25, 5) for k in range(6)), 1.0)

    def test_chi2_calibration_without_replacement(self):
        """The (k-1)/(k-m) correction makes p-values uniform for fair 5-from-50 draws."""
        from engine.analysis import _adj
        r = random.Random(11)
        ps = []
        for _ in range(300):
            c = [0] * 51
            for _d in range(400):
                for x in r.sample(range(1, 51), 5):
                    c[x] += 1
            ps.append(_adj(mathx.chi2_gof(c[1:], [40.0] * 50), 50, 5)["p"])
        frac = sum(1 for p in ps if p < 0.05) / len(ps)
        self.assertLess(abs(frac - 0.05), 0.04)
        self.assertAlmostEqual(sum(ps) / len(ps), 0.5, delta=0.06)


if __name__ == "__main__":
    unittest.main()
