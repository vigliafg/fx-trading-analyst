#!/usr/bin/env python3
"""Smart Money Concepts (SMC) structure engine over daily OHLC bars.

Usage:
    python3 -I smc.py /path/to/ohlc.json [--lookback 90]

Input: JSON array of {"d","o","h","l","c"} in ascending date order.
Output: JSON with swing pivots, market-structure events (BOS / CHoCH), order
blocks, fair value gaps, liquidity pools and the premium/discount position.

Everything here is deterministic arithmetic on the bars. SMC has no single
canonical definition — the rules used are stated in RULES so a reader can
disagree with them explicitly rather than guess.
"""
import json
import sys

RULES = {
    "pivot": "fractal: a high (low) is a pivot when its high (low) exceeds the k bars on each side",
    "pivot_k": 2,
    "structure": "a CLOSE beyond the last confirmed swing high/low is a break; BOS with the trend, CHoCH against it",
    "order_block": "last opposite-coloured candle within 12 bars before the breaking close; zone is its full range",
    "fvg": "three-candle imbalance: low[i] > high[i-2] (bullish gap) or high[i] < low[i-2] (bearish gap)",
    "liquidity": "swing highs (lows) within 0.25 ATR of each other form an equal-highs (equal-lows) pool",
    "premium_discount": "50% of the high-low range of the lookback window; above is premium, below is discount",
}


def atr(bars, n=14):
    tr = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["h"], bars[i]["l"], bars[i - 1]["c"]
        tr.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(tr[:n]) / n
    for x in tr[n:]:
        a = (a * (n - 1) + x) / n
    return a


def pivots(bars, k):
    out = []
    for i in range(k, len(bars) - k):
        hi = bars[i]["h"]
        lo = bars[i]["l"]
        if all(hi >= bars[j]["h"] for j in range(i - k, i + k + 1) if j != i):
            out.append({"i": i, "kind": "H", "p": hi})
        if all(lo <= bars[j]["l"] for j in range(i - k, i + k + 1) if j != i):
            out.append({"i": i, "kind": "L", "p": lo})
    return sorted(out, key=lambda x: (x["i"], x["kind"]))


def structure(bars, pivs, k):
    """Walk the bars; confirm pivots k bars late; register breaks on close."""
    events = []
    trend = None
    last_sh = None
    last_sl = None
    by_index = {}
    for p in pivs:
        by_index.setdefault(p["i"], []).append(p)

    for i, bar in enumerate(bars):
        # a pivot at bar j is confirmed once bar j+k has closed
        j = i - k
        for p in by_index.get(j, []):
            # the reference is the MOST RECENT swing, never the running
            # extreme: keeping the running min/max leaves the level below (or
            # above) price forever in a trend, and no break is ever registered
            if p["kind"] == "H":
                last_sh = p
            else:
                last_sl = p

        close = bar["c"]
        if last_sh and close > last_sh["p"]:
            kind = "BOS" if trend == "bull" else "CHoCH"
            events.append({"i": i, "d": bar["d"], "type": kind, "dir": "bull",
                           "level": last_sh["p"], "from_i": last_sh["i"]})
            trend = "bull"
            last_sh = None
        elif last_sl and close < last_sl["p"]:
            kind = "BOS" if trend == "bear" else "CHoCH"
            events.append({"i": i, "d": bar["d"], "type": kind, "dir": "bear",
                           "level": last_sl["p"], "from_i": last_sl["i"]})
            trend = "bear"
            last_sl = None
    return events, trend


def order_blocks(bars, events):
    out = []
    for e in events[-6:]:
        i = e["i"]
        want_opposite = "bear" if e["dir"] == "bull" else "bull"
        for j in range(i - 1, max(-1, i - 13), -1):
            b = bars[j]
            colour = "bull" if b["c"] >= b["o"] else "bear"
            if colour == want_opposite:
                out.append({
                    "i": j, "d": b["d"], "dir": e["dir"],
                    "lo": min(b["o"], b["c"], b["l"]),
                    "hi": max(b["o"], b["c"], b["h"]),
                    "event": e["type"], "event_d": e["d"],
                })
                break
    # keep the most recent block per direction
    keep = {}
    for ob in out:
        keep[ob["dir"]] = ob
    return list(keep.values())


def fair_value_gaps(bars, last_close):
    out = []
    for i in range(2, len(bars)):
        a, c = bars[i - 2], bars[i]
        if bars[i - 1]["h"] - bars[i - 1]["l"] <= 0:
            continue
        if c["l"] > a["h"]:
            lo, hi, direction = a["h"], c["l"], "bull"
        elif c["h"] < a["l"]:
            lo, hi, direction = c["h"], a["l"], "bear"
        else:
            continue
        # unfilled = price has not traded back through the whole gap since
        filled = any(bars[j]["l"] <= lo and bars[j]["h"] >= hi
                     for j in range(i + 1, len(bars)))
        out.append({"i": i, "d": c["d"], "dir": direction, "lo": lo, "hi": hi,
                    "size_pips": round((hi - lo) / 0.0001, 1), "filled": filled})
    open_gaps = [g for g in out if not g["filled"]]
    return open_gaps[-4:], len(out)


def liquidity(bars, pivs, a, last_close, tol_mult=0.25):
    """Equal highs/lows cluster into pools; side is decided by where price is now."""
    tol = a * tol_mult
    highs = [p for p in pivs if p["kind"] == "H"]
    lows = [p for p in pivs if p["kind"] == "L"]
    pools = []

    def cluster(points, kind):
        used = set()
        for x in range(len(points)):
            if x in used:
                continue
            group = [points[x]]
            for y in range(x + 1, len(points)):
                if y in used:
                    continue
                if abs(points[y]["p"] - points[x]["p"]) <= tol:
                    group.append(points[y])
                    used.add(y)
            if len(group) >= 2:
                price = sum(g["p"] for g in group) / len(group)
                pools.append({
                    "kind": kind, "price": round(price, 5), "touches": len(group),
                    "last_date": bars[max(g["i"] for g in group)]["d"],
                })

    cluster(highs, "equal_highs")
    cluster(lows, "equal_lows")
    for p in pools:
        p["side"] = "above" if p["price"] > last_close else "below"
        p["dist_pips"] = round((p["price"] - last_close) / 0.0001, 1)
        p["dist_atr"] = round((p["price"] - last_close) / a, 2)
        # a pool of lows above price has already been swept: the stops are gone
        swept = (p["kind"] == "equal_lows" and p["side"] == "above") or \
                (p["kind"] == "equal_highs" and p["side"] == "below")
        p["status"] = "swept" if swept else "intact"
    pools = [p for p in pools if abs(p["dist_atr"]) <= 6]
    pools.sort(key=lambda p: abs(p["dist_atr"]))
    return pools[:4]


def premium_discount(bars, lookback):
    w = bars[-lookback:]
    hi = max(b["h"] for b in w)
    lo = min(b["l"] for b in w)
    eq = (hi + lo) / 2
    last = bars[-1]["c"]
    pos = (last - lo) / (hi - lo) if hi > lo else 0.5
    return {"high": round(hi, 5), "low": round(lo, 5), "eq": round(eq, 5),
            "position": round(pos, 3), "zone": "premium" if pos > 0.5 else "discount"}


def main():
    path = sys.argv[1]
    lookback = 90
    if "--lookback" in sys.argv:
        lookback = int(sys.argv[sys.argv.index("--lookback") + 1])

    bars = json.load(open(path))
    last = bars[-1]
    a = atr(bars)
    pivs = pivots(bars, RULES["pivot_k"])
    events, trend = structure(bars, pivs, RULES["pivot_k"])
    obs = order_blocks(bars, events)
    gaps, gap_total = fair_value_gaps(bars, last["c"])
    pools = liquidity(bars, pivs, a, last["c"])
    pd = premium_discount(bars, lookback)

    # confluence: -5 bearish .. +5 bullish
    score = 0
    notes = []
    if trend == "bear":
        score -= 2
        notes.append("struttura ribassista confermata")
    elif trend == "bull":
        score += 2
        notes.append("struttura rialzista confermata")
    if pd["zone"] == "premium":
        score -= 1
        notes.append("prezzo in premium: vendere costa meno")
    else:
        score += 1
        notes.append("prezzo in discount: comprare costa meno")
    below = [g for g in gaps if g["dir"] == "bear"]
    above = [g for g in gaps if g["dir"] == "bull"]
    if below and not above:
        score -= 1
        notes.append("gap ribassisti aperti sotto")
    if above and not below:
        score += 1
        notes.append("gap rialzisti aperti sopra")

    out = {
        "bars": len(bars),
        "from": bars[0]["d"], "to": last["d"],
        "last": {"d": last["d"], "o": last["o"], "h": last["h"], "l": last["l"], "c": last["c"]},
        "atr_pips": round(a / 0.0001, 1),
        "trend": trend,
        "events": events[-8:],
        "swings": [{"i": p["i"], "d": bars[p["i"]]["d"], "kind": p["kind"], "p": round(p["p"], 5)}
                   for p in pivs[-16:]],
        "order_blocks": obs,
        "fvg_open": gaps,
        "fvg_total": gap_total,
        "liquidity": pools,
        "premium_discount": pd,
        "score": score,
        "notes": notes,
        "rules": RULES,
    }
    json.dump(out, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
