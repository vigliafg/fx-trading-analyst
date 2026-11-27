#!/usr/bin/env python3
"""Quantitative sentiment: CFTC positioning, dollar index, volatility, yields.

    python3 -I sentiment.py [--symbol EURUSD=X]

Everything here is a number from a public feed, not an opinion about a
headline. The narrative layer, when used, is a separate, labelled thing.

Output: JSON on stdout. Every field carries its own date, because COT is
weekly and lagged — a positioning fact from six days ago is not a live fact.
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
COT_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"


def get(url, timeout=25):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read()


def cot_eur(weeks=52):
    """Net non-commercial EUR position and its percentile over the window."""
    where = urllib.parse.quote("contract_market_name='EURO FX'")
    url = f"{COT_URL}?$limit={weeks}&$order=report_date_as_yyyy_mm_dd%20DESC&$where={where}"
    rows = json.loads(get(url))
    if not rows:
        return None
    series = []
    for r in rows:
        try:
            long_ = float(r["noncomm_positions_long_all"])
            short = float(r["noncomm_positions_short_all"])
        except (KeyError, TypeError, ValueError):
            continue
        series.append({"date": r["report_date_as_yyyy_mm_dd"][:10], "net": long_ - short,
                       "long": long_, "short": short,
                       "oi": float(r.get("open_interest_all") or 0)})
    if not series:
        return None
    nets = [s["net"] for s in series]
    net = nets[0]
    pct = sum(1 for x in nets if x <= net) / len(nets)
    return {"date": series[0]["date"], "net": int(net), "long": int(series[0]["long"]),
            "short": int(series[0]["short"]), "open_interest": int(series[0]["oi"]),
            "percentile_52w": round(pct, 2), "weeks": len(series),
            "net_4w_ago": int(nets[4]) if len(nets) > 4 else None}


def yahoo_last(symbol, rng="6mo"):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{urllib.parse.quote(symbol, safe='')}?interval=1d&range={rng}")
    raw = json.loads(get(url))["chart"]["result"][0]
    closes = [c for c in raw["indicators"]["quote"][0]["close"] if c is not None]
    return closes


def series_facts(symbol, label):
    try:
        closes = yahoo_last(symbol)
    except Exception:  # noqa: BLE001 - a missing proxy must not break the report
        return None
    if len(closes) < 55:
        return None
    last = closes[-1]
    sma50 = sum(closes[-50:]) / 50
    chg20 = (last / closes[-21] - 1) * 100 if len(closes) > 21 else None
    pct = sum(1 for c in closes if c <= last) / len(closes)
    return {"label": label, "last": round(last, 3),
            "sma50": round(sma50, 3), "above_sma50": last > sma50,
            "chg_20d_pct": round(chg20, 2) if chg20 is not None else None,
            "percentile_6m": round(pct, 2)}


def collect(symbol="EURUSD=X"):
    if "--symbol" in sys.argv:
        symbol = sys.argv[sys.argv.index("--symbol") + 1]

    cot = cot_eur()
    dxy = series_facts("DX-Y.NYB", "dollaro")
    vix = series_facts("^VIX", "volatilità")
    tnx = series_facts("^TNX", "rendimento 10 anni USA")

    notes, score = [], 0

    if cot:
        p = cot["percentile_52w"]
        if p <= 0.1:
            notes.append(f"posizionamento ai minimi ({cot['net']:+,} contratti, {p*100:.0f}° percentile): "
                         f"short molto affollato, rischio di copertura")
            score += 1          # crowded short: contrarian tilt, small
        elif p >= 0.9:
            notes.append(f"posizionamento ai massimi ({cot['net']:+,} contratti, {p*100:.0f}° percentile): "
                         f"long affollato")
            score -= 1
        else:
            notes.append(f"posizionamento neutro ({cot['net']:+,} contratti, {p*100:.0f}° percentile)")
        if cot["net_4w_ago"] is not None:
            delta = cot["net"] - cot["net_4w_ago"]
            notes.append(f"variazione in quattro settimane: {delta:+,} contratti")

    if dxy:
        if dxy["above_sma50"] and (dxy["chg_20d_pct"] or 0) > 0:
            notes.append(f"dollaro sopra la media a 50 sedute e in salita ({dxy['chg_20d_pct']:+.2f}% in 20): "
                         f"pressione sull'euro")
            score -= 2
        elif not dxy["above_sma50"] and (dxy["chg_20d_pct"] or 0) < 0:
            notes.append(f"dollaro sotto la media a 50 sedute e in calo ({dxy['chg_20d_pct']:+.2f}% in 20): "
                         f"sostegno all'euro")
            score += 2
        else:
            notes.append("dollaro senza direzione netta")

    if vix:
        if vix["percentile_6m"] >= 0.8:
            notes.append(f"volatilità elevata (VIX {vix['last']:.1f}, {vix['percentile_6m']*100:.0f}° percentile): "
                         f"avversione al rischio, sfavorevole all'euro")
            score -= 1
        elif vix["percentile_6m"] <= 0.2:
            notes.append(f"volatilità compressa (VIX {vix['last']:.1f}): propensione al rischio")
            score += 1

    if tnx and tnx["chg_20d_pct"] is not None:
        notes.append(f"rendimento USA a 10 anni {tnx['last']:.2f}%, {tnx['chg_20d_pct']:+.1f}% in 20 sedute")

    return {"cot": cot, "dxy": dxy, "vix": vix, "tnx": tnx,
            "score": max(-4, min(4, score)), "notes": notes}


def main():
    symbol = "EURUSD=X"
    if "--symbol" in sys.argv:
        symbol = sys.argv[sys.argv.index("--symbol") + 1]
    json.dump(collect(symbol), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
