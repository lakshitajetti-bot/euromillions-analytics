"""Assemble the static website: copy site/ to _site/ and add compact data files."""
from __future__ import annotations

import json
import os
import shutil
import sys

from . import predictions, store

ROOT = store.ROOT
OUT = os.environ.get("EM_SITE_OUT", os.path.join(ROOT, "_site"))


def _read(name, default=None):
    p = os.path.join(store.DATA_DIR, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def _write(name, obj):
    with open(os.path.join(OUT, "data", name), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, separators=(",", ":"), ensure_ascii=False)


def build() -> str:
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    shutil.copytree(os.path.join(ROOT, "site"), OUT)
    os.makedirs(os.path.join(OUT, "data"), exist_ok=True)
    db = store.load()
    draws = [{"date": r["date"], "weekday": r["weekday"], "main": r["main"], "stars": r["stars"],
              "star_max": r["star_max"], "era": r["era"], "draw_number": r.get("draw_number"),
              "jackpot": r.get("jackpot"), "jackpot_gbp": r.get("jackpot_gbp"), "prizes": r.get("prizes"),
              "jackpot_winners": r.get("jackpot_winners"),
              "rollover": r.get("rollover"), "sources": r["sources"], "flags": r.get("flags", [])}
             for r in db["draws"]]
    _write("draws.json", {"updated_at": db.get("updated_at"), "draws": draws,
                          "quarantine": db.get("quarantine", []), "conflicts": db.get("conflicts", []),
                          "change_log": db.get("change_log", [])[-50:]})
    _write("analysis.json", _read("analysis.json", {}))
    _write("backtest.json", _read("backtest.json", {}))
    _write("evaluations.json", _read("evaluations.json", {"draws": {}}))
    _write("status.json", _read("status.json", {}))
    _write("predictions.json", {"batches": predictions.list_batches(), "chain": predictions.verify_chain()})
    shutil.copy(os.path.join(store.DATA_DIR, "draws.csv"), os.path.join(OUT, "data", "draws.csv"))
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    with open(os.path.join(OUT, "js", "config.js"), "w", encoding="utf-8") as fh:
        fh.write("window.EM_CONFIG = " + json.dumps({"repo": repo}) + ";\n")
    with open(os.path.join(OUT, ".nojekyll"), "w") as fh:
        fh.write("")
    return OUT


if __name__ == "__main__":
    print(build())
    sys.exit(0)
