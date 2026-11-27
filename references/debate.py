#!/usr/bin/env python3
"""Three risk appetites over the same evidence.

    python3 -I debate.py /path/to/evidence.json

The three analysts are NOT three opinions about the same numbers — they are
three weighting functions over the same signals. Their disagreement is the
product: it measures how much the conclusion depends on risk appetite.

Input (JSON):
    {"structure": "bear|bull|none", "macd": -0.008, "rsi": 24.6,
     "pd_position": 0.08, "sentiment_score": -2,
     "analog_up_rate_5d": 0.544, "analog_median_5d": 0.084,
     "forecast_p50": 1.0902, "last": 1.0937,
     "invalidation_up": 1.099, "invalidation_down": 1.088}

Output: JSON with the three stances and the weighted verdict.
"""
from __future__ import annotations

import json
import statistics as st
import sys

ANALYSTS = {
    "prudente": {
        "weights": {"structure": 0.30, "momentum": 0.20, "sentiment": 0.25,
                    "analog": 0.25, "position": 0.35},
        "threshold": 0.34, "max_size": 45,
        "brief": "Vuole tre conferme su tre prima di muoversi. Teme più di entrare "
                 "troppo tardi che di restare fuori.",
    },
    "neutrale": {
        "weights": {"structure": 0.30, "momentum": 0.25, "sentiment": 0.20,
                    "analog": 0.25, "position": 0.20},
        "threshold": 0.16, "max_size": 65,
        "brief": "Pesa tutto allo stesso modo. Agisce con due conferme su tre.",
    },
    "aggressivo": {
        "weights": {"structure": 0.50, "momentum": 0.30, "sentiment": 0.05,
                    "analog": 0.15, "position": 0.00},
        "threshold": 0.06, "max_size": 100,
        "brief": "Segue la direzione e la spinta del prezzo. Un prezzo in zona "
                 "estrema non lo frena: è lì che entra.",
    },
}


def clamp(v, lo=-1.0, hi=1.0):
    return max(lo, min(hi, v))


def signals(ev):
    """Each signal in [-1, +1]; positive means bullish EUR."""
    s = {}
    s["structure"] = {"bear": -1.0, "bull": 1.0}.get(ev.get("structure"), 0.0)
    s["momentum"] = -1.0 if (ev.get("macd") or 0) < 0 else 1.0
    senti = ev.get("sentiment_score") or 0
    s["sentiment"] = clamp(senti / 4.0)
    up = ev.get("analog_up_rate_5d")
    s["analog"] = clamp((up - 0.5) * 4) if up is not None else 0.0
    pos = ev.get("pd_position")
    # contrarian: near the bottom of the range is a bad place to sell
    s["position"] = clamp((0.5 - pos) * 2) if pos is not None else 0.0
    return s


def stance_for(name, cfg, sig):
    score = sum(cfg["weights"][k] * v for k, v in sig.items()) / sum(cfg["weights"].values())
    if score >= cfg["threshold"]:
        side = "long"
    elif score <= -cfg["threshold"]:
        side = "short"
    else:
        side = "flat"
    size = 0 if side == "flat" else round(min(cfg["max_size"], abs(score) * cfg["max_size"] * 1.6))
    return {"analyst": name, "brief": cfg["brief"], "score": round(score, 3),
            "stance": side, "size_pct": size,
            "reason": explain(sig, side)}


def explain(sig, side):
    """Which signals drove the call, in order of weight."""
    ordered = sorted(sig.items(), key=lambda kv: -abs(kv[1]))
    words = {"structure": "la direzione del prezzo", "momentum": "la spinta",
             "sentiment": "le posizioni degli altri", "analog": "i precedenti storici",
             "position": "la posizione nel range"}
    top = [words[k] for k, v in ordered[:2] if abs(v) > 0.05]
    if side == "flat":
        return "segnali in contrasto: " + (", ".join(top) if top else "nessun segnale forte")
    return "pesa soprattutto " + " e ".join(top)


def run(ev):
    sig = signals(ev)
    stances = [stance_for(n, c, sig) for n, c in ANALYSTS.items()]

    # weighted verdict: each analyst counts in proportion to its conviction
    weight = [max(abs(x["score"]), 0.05) for x in stances]
    signed = [{"long": 1, "short": -1, "flat": 0}[x["stance"]] * w
              for x, w in zip(stances, weight)]
    net = sum(signed) / sum(weight)

    if net > 0.34:
        verdict, klass = "Long", "bull"
    elif net < -0.34:
        verdict, klass = "Short", ""
    else:
        verdict, klass = "Nessuna posizione", "neutral"

    sides = [x["stance"] for x in stances]
    if len(set(sides)) == 1:
        agreement = "unanimità"
    elif sides.count("flat") == 1:
        agreement = "due su tre"
    else:
        agreement = "divergenza piena"

    spread = round(st.pstdev([signed[i] / weight[i] for i in range(3)]), 3)

    return {
        "signals": {k: round(v, 3) for k, v in sig.items()},
        "analysts": stances,
        "verdict": verdict, "verdict_class": klass,
        "net": round(net, 3), "agreement": agreement, "spread": spread,
        "size_pct": round(sum(x["size_pct"] for x in stances) / 3),
        "disagreement": ("bassa" if agreement == "unanimità" else
                         ("media" if agreement == "due su tre" else "alta")),
    }


def main():
    json.dump(run(json.load(open(sys.argv[1]))), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
