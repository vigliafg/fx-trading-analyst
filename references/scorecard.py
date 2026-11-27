#!/usr/bin/env python3
"""The report grades itself.

Every run appends its scenario bands to a CSV. On each later run, rows whose
target session has closed are scored against the realized close. Over time the
table answers the only question that matters: when this report said 71%, did
the base case happen 71 times out of 100?

    python3 -I scorecard.py --record '<json row>' --bars /path/to/bars.json
    python3 -I scorecard.py --report --bars /path/to/bars.json

Row JSON: {"date","ticker","base_lo","base_hi","down_lo","down_hi","up_lo","up_hi",
           "p_base","p_down","p_up","last"}
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

CSV_PATH = Path(os.path.expanduser("~/.local/share/fx-report/scenarios.csv"))
FIELDS = ["date", "ticker", "last", "base_lo", "base_hi", "down_lo", "down_hi",
          "up_lo", "up_hi", "p_base", "p_down", "p_up", "outcome", "scored_on"]


def load_rows():
    if not CSV_PATH.exists():
        return []
    with CSV_PATH.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def save_rows(rows):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def outcome_for(row, close):
    lo, hi = float(row["base_lo"]), float(row["base_hi"])
    if close < lo:
        return "down"
    if close > hi:
        return "up"
    return "base"


def score(rows, bars):
    closes = {b["d"]: b["c"] for b in bars}
    days = sorted(closes)
    changed = False
    for row in rows:
        if row.get("outcome"):
            continue
        later = [d for d in days if d > row["date"]]
        if not later:
            continue                      # target session has not closed yet
        target = later[0]
        row["outcome"] = outcome_for(row, closes[target])
        row["scored_on"] = target
        changed = True
    return changed


def summarize(rows):
    scored = [r for r in rows if r.get("outcome")]
    if not scored:
        return {"n": 0}
    hits = {"base": 0, "down": 0, "up": 0}
    for r in scored:
        hits[r["outcome"]] += 1
    n = len(scored)
    # calibration: mean predicted probability for the bucket that actually happened
    exp = 0.0
    for r in scored:
        exp += float(r[f"p_{r['outcome']}"]) / 100.0
    calib = exp / n
    real = max(hits.values()) / n
    return {
        "n": n,
        "hits": hits,
        "base_rate": round(hits["base"] / n, 3),
        "avg_confidence": round(calib, 3),
        "accuracy": round((hits["base"] + hits["down"] + hits["up"]) / n, 3),
        "recent": [{"date": r["date"], "outcome": r["outcome"],
                    "scored_on": r["scored_on"]} for r in scored[-10:]],
        "last": scored[-1]["date"] if scored else None,
    }


def main():
    args = sys.argv[1:]
    bars = json.load(open(args[args.index("--bars") + 1])) if "--bars" in args else []
    rows = load_rows()

    if "--record" in args:
        payload = json.loads(args[args.index("--record") + 1])
        if any(r["date"] == payload["date"] for r in rows):
            rows = [r for r in rows if r["date"] != payload["date"]]
        rows.append({k: payload.get(k, "") for k in FIELDS})
        rows.sort(key=lambda r: r["date"])

    changed = score(rows, bars) if bars else False
    if "--record" in args or changed:
        save_rows(rows)

    if "--report" in args or "--record" in args:
        json.dump(summarize(rows), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
