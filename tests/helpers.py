"""Test helpers: isolate every data path in a temporary directory."""
import datetime as dt
import os
import random
import tempfile

from engine import analysis, backtest, pipeline, predictions, rules, sources, store


def isolate():
    d = tempfile.mkdtemp(prefix="emtest-")
    os.makedirs(os.path.join(d, "predictions"))
    store.DATA_DIR = d
    store.DRAWS_PATH = os.path.join(d, "draws.json")
    store.CSV_PATH = os.path.join(d, "draws.csv")
    sources.RAW_DIR = os.path.join(d, "raw")
    sources.CORRECTIONS_PATH = os.path.join(d, "corrections.json")
    predictions.PRED_DIR = os.path.join(d, "predictions")
    predictions.EVAL_PATH = os.path.join(d, "evaluations.json")
    backtest.CACHE_PATH = os.path.join(d, "backtest_cache.json")
    backtest.OUT_PATH = os.path.join(d, "backtest.json")
    analysis.OUT_PATH = os.path.join(d, "analysis.json")
    pipeline.STATUS_PATH = os.path.join(d, "status.json")
    return d


def synthetic_draws(start=dt.date(2016, 9, 27), n=200, seed=1):
    """Random but valid draws on the real Tue/Fri schedule (for tests only)."""
    r = random.Random(seed)
    out, d = [], start
    while len(out) < n:
        if rules.is_draw_day(d):
            smax = rules.star_max_for(d)
            out.append(store.make_record(d.isoformat(), r.sample(range(1, 51), 5), r.sample(range(1, smax + 1), 2), "win2day"))
        d += dt.timedelta(days=1)
    return out
