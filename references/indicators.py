#!/usr/bin/env python3
"""FX indicator + forecast engine.

Usage:
    python3 -I indicators.py /tmp/fx.json [horizon]

Input: frankfurter JSON {"base","date","rates":{"USD":...}} with one rate per
business day. Output: JSON on stdout with the indicator block, the bootstrap
percentiles and the key levels.

- Reads only its argument path (safe under `python3 -I` on untrusted data).
- Standard library only: no pandas/numpy dependency.
"""
import json
import random
import sys


# ---------- series helpers ----------

def load(path, quote="USD"):
    raw = json.load(open(path))["rates"]
    keys = sorted(raw)
    return keys, [raw[k][quote] for k in keys]


def sma(p, n):
    return sum(p[-n:]) / n


def ema(p, n):
    k = 2 / (n + 1)
    e = p[0]
    for x in p[1:]:
        e = x * k + e * (1 - k)
    return e


def rsi(p, n=14):
    gains, losses = [], []
    for i in range(1, len(p)):
        ch = p[i] - p[i - 1]
        gains.append(max(ch, 0.0))
        losses.append(max(-ch, 0.0))
    ag, al = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(gains)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def atr(p, n=14):
    tr = [abs(p[i] - p[i - 1]) for i in range(1, len(p))]
    a = sum(tr[:n]) / n
    for x in tr[n:]:
        a = (a * (n - 1) + x) / n
    return a


def stdev(xs):
    m = sum(xs) / len(xs)
    return (sum((x - m) ** 2 for x in xs) / len(xs)) ** 0.5


def bollinger(p, n=20, k=2.0):
    w = p[-n:]
    m = sum(w) / n
    sd = stdev(w)
    return m - k * sd, m, m + k * sd


def ewma_vol(rets, lam=0.94):
    v = stdev(rets[:30]) ** 2
    for r in rets[30:]:
        v = lam * v + (1 - lam) * r * r
    return v ** 0.5


# ---------- bootstrap ----------

def bootstrap(px, rets, horizon=5, n=120000, seed=7):
    rng = random.Random(seed)
    paths = []
    for _ in range(n):
        p, path = px[-1], []
        for _ in range(horizon):
            p *= 1 + rng.choice(rets)
            path.append(p)
        paths.append(path)
    out = []
    for h in range(horizon):
        col = sorted(x[h] for x in paths)
        pick = lambda q: col[int(q * (len(col) - 1))]
        out.append({
            "h": h + 1,
            "p5": round(pick(.05), 4), "p25": round(pick(.25), 4),
            "p50": round(pick(.50), 4), "p75": round(pick(.75), 4),
            "p95": round(pick(.95), 4),
            "pUp": round(sum(1 for v in col if v > px[-1]) / n, 3),
        })
    return out


# ---------- main ----------

def main():
    path = sys.argv[1]
    horizon = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    keys, px = load(path)
    last = px[-1]
    rets = [px[i] / px[i - 1] - 1 for i in range(1, len(px))]
    pip = 0.0001
    a = atr(px)

    def pipd(x):
        return round((x - last) / pip, 1)

    def atrd(x):
        return round((x - last) / a, 2) if a else None

    lo_bb, mid_bb, hi_bb = bollinger(px)
    dvol = stdev(rets)

    consecutive = 0
    for i in range(len(px) - 1, 0, -1):
        if (px[i] < px[i - 1]) == (px[-1] < px[-2]):
            consecutive += 1
        else:
            break

    s20, s50 = sma(px, 20), sma(px, 50)
    s100 = sma(px, 100) if len(px) >= 100 else None

    levels = [
        {"name": "Bollinger inferiore (20,2)", "value": round(lo_bb, 4)},
        {"name": "Minimo 20 sedute (precedente)", "value": round(min(px[-21:-1]), 4)},
        {"name": "SMA10", "value": round(sma(px, 10), 4)},
        {"name": "SMA20", "value": round(s20, 4)},
        {"name": "SMA50", "value": round(s50, 4)},
    ]
    if s100:
        levels.append({"name": "SMA100", "value": round(s100, 4)})

    out = {
        "quote_date": keys[-1],
        "n_obs": len(px),
        "first_date": keys[0],
        "last": last,
        "sma": {n: round(sma(px, n), 4) for n in (5, 10, 20, 50) if len(px) >= n},
        "sma100": round(s100, 4) if s100 else None,
        "rsi14": round(rsi(px), 1),
        "macd": round(ema(px, 12) - ema(px, 26), 5),
        "ema12": round(ema(px, 12), 4),
        "ema26": round(ema(px, 26), 4),
        "bollinger": {"lo": round(lo_bb, 4), "mid": round(mid_bb, 4), "hi": round(hi_bb, 4)},
        "atr_pips": round(a / pip, 1),
        "daily_vol_pct": round(dvol * 100, 3),
        "ann_vol_pct": round(dvol * (252 ** 0.5) * 100, 2),
        "ewma_vol_pct": round(ewma_vol(rets) * 100, 3),
        "period_high": {"date": keys[px.index(max(px))], "value": max(px)},
        "period_low": {"date": keys[px.index(min(px))], "value": min(px)},
        "drawdown_from_high_pct": round((last / max(px) - 1) * 100, 2),
        "chg_1m_pct": round((last / px[-21] - 1) * 100, 2) if len(px) > 21 else None,
        "chg_3m_pct": round((last / px[-63] - 1) * 100, 2) if len(px) > 63 else None,
        "consecutive_closes": consecutive,
        "dist_sma20_pct": round((last / s20 - 1) * 100, 2),
        "dist_sma50_pct": round((last / s50 - 1) * 100, 2),
        "dist_sma100_pct": round((last / s100 - 1) * 100, 2) if s100 else None,
        "levels": [{**l, "pips": pipd(l["value"]), "atr": atrd(l["value"])} for l in levels],
        "forecast": bootstrap(px, rets, horizon),
    }
    json.dump(out, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
