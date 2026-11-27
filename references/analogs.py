#!/usr/bin/env python3
"""Conditional historical analogues.

    python3 -I analogs.py /path/to/daily.json [--horizons 1,5,20]

Input: JSON array of {"d","o","h","l","c"} in ascending date order, long
history (5-10 years ideal).

For the CURRENT state it finds earlier sessions with a similar state and
reports what happened next. Look-ahead is avoided: the state at day t uses
only bars up to t, and the forward return starts at t+1.

State definition (deliberately coarse — the sample gets thin fast):
    - RSI(14) bucket
    - price above / below SMA(50)
    - distance from the 20-session low, in ATR(14)
"""
from __future__ import annotations

import json
import statistics as st
import sys

PIP = 0.0001
BUCKETS = [(0, 30, "rsi<30"), (30, 45, "30-45"), (45, 55, "45-55"),
           (55, 70, "55-70"), (70, 101, "rsi>70")]


def rsi_series(closes, n=14):
    out = [None] * len(closes)
    gains, losses = [], []
    for i in range(1, len(closes)):
        ch = closes[i] - closes[i - 1]
        gains.append(max(ch, 0.0))
        losses.append(max(-ch, 0.0))
    if len(gains) < n:
        return out
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    out[n + 1] = 100 - 100 / (1 + ag / al) if al else 100.0
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
        out[i + 1] = 100 - 100 / (1 + ag / al) if al else 100.0
    return out


def atr_series(bars, n=14):
    out = [None] * len(bars)
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["h"], bars[i]["l"], bars[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < n:
        return out
    a = sum(trs[:n]) / n
    out[n + 1] = a
    for i in range(n, len(trs)):
        a = (a * (n - 1) + trs[i]) / n
        out[i + 1] = a
    return out


def bucket(r):
    for lo, hi, name in BUCKETS:
        if lo <= r < hi:
            return name
    return "rsi>70"


def analyze(bars, horizons=(1, 5, 20)):
    """Return the conditional-forward-return table for the current state."""
    horizons = list(horizons)
    closes = [b["c"] for b in bars]
    n = len(bars)
    rsis = rsi_series(closes)
    atrs = atr_series(bars)
    sma50 = [None] * n
    for i in range(49, n):
        sma50[i] = sum(closes[i - 49:i + 1]) / 50

    def state(i):
        if rsis[i] is None or atrs[i] is None or sma50[i] is None or i < 20:
            return None
        low20 = min(b["l"] for b in bars[i - 19:i + 1])
        return {
            "bucket": bucket(rsis[i]),
            "above_sma": closes[i] > sma50[i],
            "dist_low_atr": (closes[i] - low20) / atrs[i] if atrs[i] else 0,
        }

    cur = state(n - 1)
    if cur is None:
        return {"error": "storia troppo corta"}

    matches = []
    for i in range(60, n - max(horizons)):
        s = state(i)
        if s is None:
            continue
        if s["bucket"] != cur["bucket"] or s["above_sma"] != cur["above_sma"]:
            continue
        if abs(s["dist_low_atr"] - cur["dist_low_atr"]) > 0.6:
            continue
        matches.append(i)

    # widen the distance tolerance if the sample is thin
    if len(matches) < 30:
        matches = [i for i in range(60, n - max(horizons))
                   if (s := state(i)) and s["bucket"] == cur["bucket"]
                   and s["above_sma"] == cur["above_sma"]]

    result = {"state": {"bucket": cur["bucket"], "above_sma50": cur["above_sma"],
                        "dist_from_20d_low_atr": round(cur["dist_low_atr"], 2)},
              "matches": len(matches), "history_bars": n,
              "horizons": {}}

    for h in horizons:
        rets = []
        for i in matches:
            j = i + h
            if j < n:
                rets.append(closes[j] / closes[i] - 1)
        if not rets:
            result["horizons"][str(h)] = None
            continue
        rets.sort()
        q = lambda t: rets[int(t * (len(rets) - 1))]  # noqa: E731
        result["horizons"][str(h)] = {
            "n": len(rets),
            "median_pct": round(st.median(rets) * 100, 3),
            "p25_pct": round(q(.25) * 100, 3),
            "p75_pct": round(q(.75) * 100, 3),
            "p05_pct": round(q(.05) * 100, 3),
            "p95_pct": round(q(.95) * 100, 3),
            "up_rate": round(sum(1 for r in rets if r > 0) / len(rets), 3),
            "worst_pct": round(min(rets) * 100, 2),
            "best_pct": round(max(rets) * 100, 2),
        }
    return result


def main():
    path = sys.argv[1]
    horizons = [1, 5, 20]
    if "--horizons" in sys.argv:
        horizons = [int(x) for x in sys.argv[sys.argv.index("--horizons") + 1].split(",")]
    json.dump(analyze(json.load(open(path)), horizons), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
