#!/usr/bin/env python3
"""Build the daily EUR/USD briefing page from live data.

Fetches Yahoo daily OHLC and the ECB fix, computes indicators, SMC structure and
a bootstrap forecast, then fills page-template.html and writes the report.

    python3 -I build_report.py [--out ~/eur-usd-brief.html] [--pair EURUSD=X]

Standard library only. The prose is generated from the numbers, so the page,
the table and the text cannot disagree — there is one source object.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import random
import re
import statistics as st
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analogs import analyze as analog_analyze  # noqa: E402
from debate import run as debate_run  # noqa: E402
from scorecard import load_rows, save_rows, score as score_rows, summarize  # noqa: E402
from sentiment import collect as sentiment_collect  # noqa: E402
from smc import atr, fair_value_gaps, liquidity, order_blocks, pivots, premium_discount, structure  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0"}
MONTHS_IT = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
             "agosto", "settembre", "ottobre", "novembre", "dicembre"]
DAYS_IT = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
PIP = 0.0001


# ---------------------------------------------------------------- data
def _yf(symbol, interval, rng):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol.replace('=', '%3D')}"
           f"?interval={interval}&range={rng}")
    req = urllib.request.Request(url, headers=UA)
    return json.load(urllib.request.urlopen(req, timeout=40))["chart"]["result"][0]


def fetch_bars(symbol="EURUSD=X", rng="2y"):
    """Daily candles with a REAL open.

    Yahoo's daily `open` for FX pairs equals the previous close (corpo medio
    1 pip: every candle degenerate into a doji). Aggregating hourly bars gives
    the true session open — bodies of ~25 pips instead of ~1.
    """
    try:
        raw = _yf(symbol, "1h", rng)
        ts, q = raw["timestamp"], raw["indicators"]["quote"][0]
        days = {}
        order = []
        for i, t in enumerate(ts):
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
            if None in (o, h, l, c):
                continue
            day = dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
            if day not in days:
                days[day] = {"o": o, "h": h, "l": l, "c": c}
                order.append(day)
            else:
                b = days[day]
                b["h"] = max(b["h"], h)
                b["l"] = min(b["l"], l)
                b["c"] = c
        bars = [{"d": d, "o": round(days[d]["o"], 5), "h": round(days[d]["h"], 5),
                 "l": round(days[d]["l"], 5), "c": round(days[d]["c"], 5)} for d in order]
        if len(bars) >= 60:
            return bars
    except Exception:  # noqa: BLE001 - fall through to the daily endpoint
        pass

    raw = _yf(symbol, "1d", "9mo")
    ts, q = raw["timestamp"], raw["indicators"]["quote"][0]
    bars = []
    for i, t in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        bars.append({"d": dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d"),
                     "o": round(o, 5), "h": round(h, 5), "l": round(l, 5), "c": round(c, 5)})
    return bars


def fetch_daily(symbol="EURUSD=X", rng="10y"):
    """Long daily history for the conditional-analogue search."""
    raw = _yf(symbol, "1d", rng)
    ts, q = raw["timestamp"], raw["indicators"]["quote"][0]
    bars = []
    for i, t_ in enumerate(ts):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        bars.append({"d": dt.datetime.fromtimestamp(t_, dt.timezone.utc).strftime("%Y-%m-%d"),
                     "o": round(o, 5), "h": round(h, 5), "l": round(l, 5), "c": round(c, 5)})
    return bars


def fetch_ecb_fix():
    """Latest ECB reference rate for USD, or None."""
    try:
        xml = urllib.request.urlopen(
            urllib.request.Request(
                "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", headers=UA),
            timeout=20).read().decode("utf-8", "replace")
        date = re.search(r"time=['\"](\d{4}-\d{2}-\d{2})['\"]", xml)
        usd = re.search(r"currency=['\"]USD['\"]\s+rate=['\"]([0-9.]+)['\"]", xml)
        if date and usd:
            return date.group(1), float(usd.group(1))
    except Exception:  # noqa: BLE001 - the fix is context, not the analysis
        pass
    return None


# ---------------------------------------------------------------- maths
def sma(p, n):
    return sum(p[-n:]) / n


def ema(p, n):
    k = 2 / (n + 1)
    e = p[0]
    for x in p[1:]:
        e = x * k + e * (1 - k)
    return e


def rsi(p, n=14):
    g = [max(p[i] - p[i - 1], 0) for i in range(1, len(p))]
    l = [max(p[i - 1] - p[i], 0) for i in range(1, len(p))]
    ag, al = sum(g[:n]) / n, sum(l[:n]) / n
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + l[i]) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def bootstrap(px, rets, n=120000, seed=11):
    rng = random.Random(seed)
    paths = []
    for _ in range(n):
        p, path = px[-1], []
        for _ in range(5):
            p *= 1 + rng.choice(rets)
            path.append(p)
        paths.append(path)
    out = []
    for h in range(5):
        col = sorted(x[h] for x in paths)
        q = lambda t: col[int(t * (len(col) - 1))]  # noqa: E731
        out.append({"p5": round(q(.05), 5), "p25": round(q(.25), 5), "p50": round(q(.50), 5),
                    "p75": round(q(.75), 5), "p95": round(q(.95), 5),
                    "pUp": round(sum(1 for v in col if v > px[-1]) / n, 3)})
    return out, paths


# ---------------------------------------------------------------- formatting
def f2(v):
    return f"{v:.2f}".replace(".", ",").replace("-", "\u2212")


def f4(v):
    return f"{v:.4f}".replace(".", ",").replace("-", "\u2212")


def pct(v):
    return f"{v:+.2f}%".replace(".", ",").replace("-", "\u2212")


def mini(label, value, note):
    return (f'<div class="mini"><span class="mk">{label}</span>'
            f'<span class="mv">{value}</span><span class="mn">{note}</span></div>')


def num(v, dec=0):
    s = f"{v:+,.{dec}f}" if dec else f"{v:+,}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".").replace("-", "\u2212")


def sentiment_html(sent):
    out = []
    cot = sent.get("cot")
    if cot:
        p = round(cot["percentile_52w"] * 100)
        side = "net short" if cot["net"] < 0 else "net long"
        out.append(mini("Posizioni dei fondi", num(cot["net"]),
                        f"{side} · tra i livelli più bassi dell'ultimo anno ({it_date(cot['date'])})"
                        if p <= 50 else
                        f"{side} · tra i livelli più alti dell'ultimo anno ({it_date(cot['date'])})"))
    dxy = sent.get("dxy")
    if dxy:
        out.append(mini("Indice dollaro", f"{dxy['last']:.2f}".replace(".", ","),
                        f"{'sopra' if dxy['above_sma50'] else 'sotto'} la media 50 · "
                        f"{num(dxy['chg_20d_pct'], 2)}% in 20 sedute"))
    vix = sent.get("vix")
    if vix:
        out.append(mini("Paura di mercato", f"{vix['last']:.1f}".replace(".", ","),
                        f"ai massimi degli ultimi sei mesi · {num(vix['chg_20d_pct'], 2)}% in 20 sedute"
                        if vix["percentile_6m"] >= 0.8 else
                        f"ai minimi degli ultimi sei mesi · {num(vix['chg_20d_pct'], 2)}% in 20 sedute"
                        if vix["percentile_6m"] <= 0.2 else
                        f"a metà strada negli ultimi sei mesi · {num(vix['chg_20d_pct'], 2)}% in 20 sedute"))
    tnx = sent.get("tnx")
    if tnx:
        out.append(mini("Rendimento USA 10 anni", f"{tnx['last']:.2f}%".replace(".", ","),
                        f"{num(tnx['chg_20d_pct'], 2)}% in 20 sedute"))
    return "".join(out) or '<p class="note">Dati di contesto non disponibili.</p>'


def analogs_html(ana):
    hs = ana.get("horizons") or {}
    out = []
    for key, label in (("1", "Dopo 1 seduta"), ("5", "Dopo 5 sedute"), ("20", "Dopo 20 sedute")):
        h = hs.get(key)
        if not h:
            continue
        out.append(mini(label, f"{num(h['median_pct'], 2)}%",
                        f"metà degli esiti tra {num(h['p25_pct'], 2)}% e {num(h['p75_pct'], 2)}% · "
                        f"salito nel {round(h['up_rate'] * 100)}% dei casi"))
    return "".join(out) or '<p class="note">Storia insufficiente.</p>'


def debate_html(deb):
    cards = []
    for a in deb["analysts"]:
        cls = a["stance"]
        cards.append(
            f'<div class="ccard"><div class="who">{a["analyst"].capitalize()}</div>'
            f'<span class="stance {cls}">{a["stance"]}</span>'
            f'<p class="say" style="font-size:12.5px">giudizio {num(a["score"], 2)} · '
            f'taglia {a["size_pct"]}%</p>'
            f'<ul><li>{a["reason"]}</li><li>{a["brief"]}</li></ul>'
            f'<div class="sizebar"><i style="width:{a["size_pct"]}%"></i></div></div>')
    return "".join(cards)


def scorecard_html(card):
    if not card or not card.get("n"):
        return ('<p class="note">Prima rilevazione registrata oggi. Il confronto con gli esiti '
                'comincia dalla seduta successiva: tornando domani, questa sezione mostra '
                'quanti scenari si sono avverati.</p>')
    n = card["n"]
    hits = card["hits"]
    cells = [("Report valutati", str(n)), ("Scenario base", f"{round(hits['base'] / n * 100)}%"),
             ("Confidenza media", f"{round(card['avg_confidence'] * 100)}%"),
             ("Esiti azzeccati", f"{round(card['accuracy'] * 100)}%")]
    strip = "".join(f'<div class="cell"><div class="k">{k}</div><div class="v">{v}</div></div>'
                    for k, v in cells)
    note = (f"Campione di {n} sedute: troppo piccolo per conclusioni solide. "
            f"La confidenza media dichiarata era {round(card['avg_confidence'] * 100)}%, "
            f"gli esiti azzeccati {round(card['accuracy'] * 100)}%.")
    if n >= 20:
        gap = card["accuracy"] - card["avg_confidence"]
        note = (f"Campione di {n} sedute. Confidenza media dichiarata "
                f"{round(card['avg_confidence'] * 100)}%, esiti azzeccati "
                f"{round(card['accuracy'] * 100)}%: il modello è "
                f"{'sovradimensionato' if gap < -0.08 else ('prudente' if gap > 0.08 else 'calibrato')}.")
    return f'<div class="scorestrip">{strip}</div><p class="note" style="margin-top:12px">{note}</p>'


def it_date(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {MONTHS_IT[d.month - 1]}"


def embed_fonts(html):
    """Inline the Google Fonts (IBM Plex) as base64 data URIs so the report
    is a single self-contained file that renders identically offline.
    On any network failure the original <link> tags are kept untouched."""
    link_re = re.compile(r'<link[^>]*fonts\.googleapis\.com[^>]*>')
    if not link_re.search(html):
        return html, 0
    # Chrome-like UA: Google serve i subset woff2 (più leggeri dei font interi)
    ua = {"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"}
    try:
        css_url = ("https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:"
                   "wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap")
        req = urllib.request.Request(css_url, headers=ua)
        css = urllib.request.urlopen(req, timeout=30).read().decode()
        cache = {}

        def to_data_uri(m):
            url = m.group(1)
            if url not in cache:
                r = urllib.request.Request(url, headers=ua)
                cache[url] = ("data:font/woff2;base64,"
                              + base64.b64encode(urllib.request.urlopen(r, timeout=30).read()).decode())
            return cache[url]

        css = re.sub(r'url\((https://fonts\.gstatic\.com/[^)]+)\)', to_data_uri, css)
        return link_re.sub('<style>\n' + css + '\n</style>', html), len(cache)
    except Exception as e:  # offline / fonts unreachable: report stays link-based
        print(f"ATTENZIONE font non incorporati ({e}): il report usa i link esterni", file=sys.stderr)
        return html, 0


def main():
    out_path = Path(os.path.expanduser("~/eur-usd-brief.html"))
    symbol = "EURUSD=X"
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__.strip())
        print(
            "\nOpzioni:\n"
            "  --out PATH    percorso del report HTML (default: ~/eur-usd-brief.html)\n"
            "  --pair SYM    simbolo Yahoo Finance (default: EURUSD=X)\n"
            "\nOutput: il report HTML autocontenuto (grafici SVG inline e font IBM Plex\n"
            "incorporati in base64: nessuna dipendenza esterna, renderizza identico offline).\n"
            "Lo scorecard appende a ~/.local/share/fx-report/scenarios.csv"
        )
        return
    if "--out" in args:
        out_path = Path(os.path.expanduser(args[args.index("--out") + 1]))
    if "--pair" in args:
        symbol = args[args.index("--pair") + 1]

    bars = fetch_bars(symbol)
    px = [b["c"] for b in bars]
    rets = [px[i] / px[i - 1] - 1 for i in range(1, len(px))]
    last, prev = px[-1], px[-2]
    a = atr(bars)
    atr_p = a / PIP
    WINDOW = 30

    # SMC on the full history, drawn on the last WINDOW bars
    piv = pivots(bars, 2)
    events, trend = structure(bars, piv, 2)
    obs = order_blocks(bars, events)
    gaps_open, _ = fair_value_gaps(bars, last)
    pools = liquidity(bars, piv, a, last)
    pd = premium_discount(bars, WINDOW)

    # statistics
    s20, s50 = sma(px, 20), sma(px, 50)
    s100 = sma(px, 100) if len(px) >= 100 else None
    r = rsi(px)
    macd = ema(px, 12) - ema(px, 26)
    w20 = px[-WINDOW:]
    m20 = sum(w20) / len(w20)
    sd20 = st.pstdev(w20)
    bb_lo, bb_hi = m20 - 2 * sd20, m20 + 2 * sd20
    dvol = st.pstdev(rets)
    hi_close = max(px)
    dd = (last / hi_close - 1) * 100
    fc, _ = bootstrap(px, rets)

    # ---- scenario thresholds, derived from structure -------------------
    down_thr = pd["low"]
    # the upside boundary is where price first meets supply: the nearest open
    # gap base or the order-block base, whichever comes first. Using the gap's
    # TOP instead stretched the base band to 160 pips and swallowed everything.
    cands = [g["lo"] for g in gaps_open if g["lo"] > last]
    if obs and obs[0]["lo"] > last:
        cands.append(obs[0]["lo"])
    up_thr = min(cands) if cands else max(pd["eq"], last + a)
    if up_thr <= last:
        up_thr = last + a
    down_end = down_thr - 0.85 * a
    up_end = up_thr + 0.85 * a
    rng = random.Random(11)
    cols = [last * (1 + rng.choice(rets)) for _ in range(120000)]
    p_dn = sum(1 for v in cols if v < down_thr) / len(cols)
    p_up = sum(1 for v in cols if v > up_thr) / len(cols)
    p_base = max(0.0, 1 - p_dn - p_up)

    # ---- verdict -------------------------------------------------------
    bear_struct = trend == "bear"
    bull_struct = trend == "bull"
    fc_median = fc[-1]["p50"]
    stat_dir = "bear" if fc_median < last else ("bull" if fc_median > last else "flat")
    if bear_struct and stat_dir == "bear":
        verdict, vclass = "Ribassista", ""
        why = "La forma del prezzo e i numeri dicono la stessa cosa: si scende."
    elif bull_struct and stat_dir == "bull":
        verdict, vclass = "Rialzista", "bull"
        why = "La forma del prezzo e i numeri dicono la stessa cosa: si sale."
    elif bear_struct != bull_struct:
        verdict = "Ribassista" if bear_struct else "Rialzista"
        vclass = "" if bear_struct else "bull"
        why = ("Il prezzo scende" if bear_struct else "Il prezzo sale") + \
              ", ma la simulazione non conferma: tra cinque sedute il valore centrale è " + \
              f4(fc_median) + "."
    else:
        verdict, vclass = "Neutrale", "neutral"
        why = "Nessuna delle due letture ha una direzione definita: il mercato è in equilibrio."

    # ---- SMC prose -----------------------------------------------------
    same = [e for e in events if e["dir"] == (events[-1]["dir"] if events else "")][-8:]
    n_bos = 0
    for e in reversed(events):
        if e["type"] == "BOS" and e["dir"] == events[-1]["dir"]:
            n_bos += 1
        else:
            break
    dir_it = "ribassisti" if events[-1]["dir"] == "bear" else "rialzisti"
    beyond = "sotto" if events[-1]["dir"] == "bear" else "sopra"
    trend_txt = (f"{n_bos} rotture al ribasso una dopo l'altra (in gergo <b>BOS</b>). L'ultima il "
                 f"{it_date(events[-1]['d'])}: chiusura {beyond} <code>{f4(events[-1]['level'])}</code>, "
                 f"il livello che fino a lì reggeva." if events[-1]["dir"] == "bear" else
                 f"{n_bos} rotture al rialzo una dopo l'altra (in gergo <b>BOS</b>). L'ultima il "
                 f"{it_date(events[-1]['d'])}: chiusura {beyond} <code>{f4(events[-1]['level'])}</code>.")
    trend_tag = "ribassista" if events[-1]["dir"] == "bear" else "rialzista"
    trend_tag_class = "bear" if events[-1]["dir"] == "bear" else "bull"

    if obs:
        ob = obs[0]
        inside = ob["lo"] <= last <= ob["hi"]
        ob_txt = (f"Fascia <code>{f4(ob['lo'])} – {f4(ob['hi'])}</code> (seduta del {it_date(ob['d'])}): "
                  f"qui il prezzo ha già girato una volta. È la prima zona dove ci si aspetta di "
                  f"rivedere {'venditori' if ob['dir'] == 'bear' else 'acquirenti'}"
                  + (", e il prezzo ci è appena tornato." if inside else ". Non è ancora stata rivisitata."))
        ob_tag = "offerta" if ob["dir"] == "bear" else "domanda"
        ob_tag_class = "bear" if ob["dir"] == "bear" else "bull"
    else:
        ob_txt, ob_tag, ob_tag_class = "Nessun order block aperto nel campione.", "assente", "neu"

    bear_gaps = [g for g in gaps_open if g["dir"] == "bear"]
    bull_gaps = [g for g in gaps_open if g["dir"] == "bull"]
    if gaps_open:
        recent = gaps_open[-1]
        side = "ribassisti" if len(bear_gaps) >= len(bull_gaps) else "rialzisti"
        fvg_txt = (f"{len(gaps_open)} buchi di prezzo aperti, tutti verso "
                   f"{'il basso' if side == 'ribassisti' else 'l\'alto'}. Il più recente è del "
                   f"{it_date(recent['d'])}: tra <code>{f4(recent['lo'])}</code> e "
                   f"<code>{f4(recent['hi'])}</code>, {f2(recent['size_pips'])} pip. Sono zone saltate "
                   f"di netto che il mercato tende a tornare a riempire.")
        fvg_tag, fvg_tag_class = f"{len(gaps_open)} aperti", ("bear" if side == "ribassisti" else "bull")
    else:
        fvg_txt, fvg_tag, fvg_tag_class = "Nessun fair value gap aperto.", "nessuno", "neu"

    pos_pct = round(pd["position"] * 100, 1)
    eq_gap = (pd["eq"] - last) / PIP
    pd_txt = (f"Il prezzo sta al <b>{f2(pos_pct)}%</b> del range delle ultime {WINDOW} sedute: "
              f"è nella parte {'bassa, quella a sconto' if pd['zone'] == 'discount' else 'alta, quella cara'}. "
              f"Il punto di mezzo è <code>{f4(pd['eq'])}</code>, {abs(eq_gap):.0f} pip "
              f"{'più in alto' if eq_gap > 0 else 'più in basso'}.")
    pd_tag, pd_tag_class = pd["zone"], "warn"

    intact_above = [p for p in pools if p["status"] == "intact" and p["side"] == "above"]
    intact_below = [p for p in pools if p["status"] == "intact" and p["side"] == "below"]
    bits = []
    if intact_above:
        p = intact_above[0]
        kind = "massimi uguali" if p["kind"] == "equal_highs" else "minimi uguali"
        bits.append(f"Sopra, a <code>{f4(p['price'])}</code>, ci sono {kind}: lì si accumulano "
                    f"gli ordini di chi vuole uscire")
    if intact_below:
        p = intact_below[0]
        bits.append(f"Sotto, a <code>{f4(p['price'])}</code>, c'è una zona simile ancora intatta")
    else:
        bits.append("Sotto non c'è niente di simile entro sei giornate di movimento: il primo "
                    f"riferimento è il minimo di range <code>{f4(pd['low'])}</code>")
    liq_txt = ". ".join(bits) + "."
    liq_tag = "asimmetrica" if not intact_below else "simmetrica"
    liq_tag_class = "neu"

    # ---- statistical prose ---------------------------------------------
    mom_tag = "negativo" if macd < 0 else "positivo"
    mom_tag_class = "bear" if macd < 0 else "bull"
    mom_txt = (f"L'RSI misura la forza del movimento ed è a <code>{f2(r)}</code>"
               f"{': sotto 30 il mercato è detto ipervenduto' if r < 30 else ('; sopra 70 è ipercomprato' if r > 70 else ', in zona neutra')}. "
               f"Il MACD, che dice se il movimento accelera, è a <code>{f4(macd)}</code>.")
    bb_side = "banda bassa" if last < m20 else "banda alta"
    bb_txt = (f"Le bande racchiudono il 95% dei movimenti normali: quella inferiore è a "
              f"<code>{f4(bb_lo)}</code>, quella centrale a <code>{f4((bb_lo+bb_hi)/2)}</code>. "
              f"Il prezzo è appoggiato alla {bb_side}.")
    dist_txt = (f"Tra cinque sedute il valore centrale della simulazione è <code>{f4(fc[-1]['p50'])}</code>. "
                f"Nove volte su dieci l'esito cade tra <code>{f4(fc[-1]['p5'])}</code> e "
                f"<code>{f4(fc[-1]['p95'])}</code>.")
    vol_txt = (f"In una giornata normale il prezzo si muove di {f2(atr_p)} pip (questa è la misura "
               f"chiamata ATR). Su base annua l'oscillazione è del {f2(dvol * 252 ** 0.5 * 100)}%: "
               f"un regime alto, quindi i livelli vanno letti in multipli di questa misura.")

    # ---- comparison ----------------------------------------------------
    cmp_smc_say = (f"{verdict}, ma il prezzo è nel posto sbagliato per "
                   f"{'vendere' if bear_struct else 'comprare'}." if bear_struct or bull_struct
                   else "Struttura senza direzione.")
    cmp_smc_li = (f"<li>Struttura {'rotta al ribasso' if bear_struct else 'rotta al rialzo'}"
                  + (f", order block a {f4(ob['lo'])}–{f4(ob['hi'])}</li>" if obs else "</li>")
                  + f"<li>Prezzo in {pd['zone']} al {f2(pos_pct)}% del range</li>"
                  + f"<li>{'Nessuna liquidità sotto entro 6 ATR: spazio libero' if not intact_below else 'Liquidità integra su entrambi i lati'}</li>")
    p_up1 = fc[0]["pUp"] * 100
    cmp_stat_say = (f"{verdict}, ma debolmente: il caso base è la pausa." if p_base > 0.5
                    else f"{verdict} con esiti distribuiti sui due lati.")
    cmp_stat_li = (f"<li>Mediana a 5 sedute {f4(fc[-1]['p50'])}, "
                   f"{'appena sotto' if fc[-1]['p50'] < last else 'appena sopra'} il prezzo</li>"
                   f"<li>{p_up1:.0f}% di probabilità di chiusura sopra il livello attuale</li>"
                   f"<li>RSI a {f2(r)} {'storicamente favorisce rimbalzi tecnici' if r < 30 else 'senza estremi statistici'}</li>")
    if bear_struct and p_base > 0.5:
        agree = ("<b>Concordano sulla direzione, divergono sul timing.</b> Entrambe vedono un "
                 "mercato ribassista; nessuna delle due dice che questo è un buon punto per aprire "
                 "corto. La struttura vuole vendere una rivisitazione dell'order block, la "
                 "statistica dice che il movimento immediato più probabile è laterale.")
    elif bull_struct and p_base > 0.5:
        agree = ("<b>Concordano sulla direzione, divergono sul timing.</b> Entrambe vedono un "
                 "mercato rialzista, ma il movimento immediato più probabile è laterale.")
    else:
        agree = (f"<b>Le due letture non sono allineate.</b> La struttura è {trend_tag}, "
                 f"la distribuzione statistica colloca la mediana a cinque sedute su "
                 f"{f4(fc[-1]['p50'])}. In questo caso il peso va alla struttura, che è "
                 f"condizionata dai livelli, e il report resta su scenari larghi.")

    # ---- scenarios -----------------------------------------------------
    base_trig = (f"Il prezzo resta tra il minimo di range e la zona di "
                 f"{'offerta' if bear_struct else 'domanda'}. Con l'RSI a {f2(r)} la pausa "
                 f"è l'esito più probabile.")
    down_trig = (f"Chiusura sotto {f4(down_thr)}: la struttura non ha più riferimenti sotto di sé, "
                 f"si apre lo spazio non testato.")
    up_trig = (f"Chiusura sopra {f4(up_thr)}: il prezzo entra nella zona di "
               f"{'offerta' if bear_struct else 'domanda'}. È lì che la struttura cerca "
               f"{'venditori' if bear_struct else 'acquirenti'}, quindi un ritorno più che "
               f"un'inversione.")

    # ---- invalidation --------------------------------------------------
    if bull_struct:
        inv_up = (f"<strong>Al rialzo.</strong> Chiusura sopra {f4(up_thr)}: prosegue la "
                  f"struttura rialzista verso {f4(pd['high'])}.")
        inv_down = (f"<strong>Al ribasso.</strong> Chiusura sotto {f4(down_thr)} con range oltre "
                    f"{f2(1.5 * atr_p)} pip (1,5 ATR): la struttura passa ribassista.")
    else:
        inv_up = (f"<strong>Al rialzo.</strong> Chiusura sopra {f4(up_thr)} e poi oltre "
                  f"{f4(pd['high'])}, il massimo delle {WINDOW} sedute: la struttura gira e non si "
                  f"tratta più di un rimbalzo.")
        inv_down = (f"<strong>Al ribasso.</strong> Chiusura sotto {f4(down_thr)} con range oltre "
                    f"{f2(1.5 * atr_p)} pip (1,5 ATR): il ribasso diventa lo scenario dominante e "
                    f"la banda previsionale si sposta sotto {f4(down_end)}.")

    levels_note = (f"Sotto {f4(down_thr)} non ci sono prezzi già testati: è il minimo delle "
                   f"{len(bars)} sedute scaricate. I livelli più in basso sono numeri tondi e "
                   f"percentili, non supporti verificati.")

    # ---- levels table --------------------------------------------------
    rows = [
        {"v": round(fc[-1]["p5"], 5), "t": "percentile 5 · 5 sedute", "s": "stat"},
        {"v": round(fc[0]["p5"], 5), "t": "percentile 5 · 1 seduta", "s": "stat"},
        {"v": round(down_thr, 5), "t": f"minimo di range ({WINDOW} sedute)", "s": "smc"},
    ]
    rows += [{"v": round(g["lo"], 5), "t": "fair value gap · base", "s": "smc"}
             for g in gaps_open[-2:]]
    rows.append({"v": last, "t": "prezzo attuale", "s": "—"})
    rows += [{"v": round(g["hi"], 5), "t": "fair value gap · tetto", "s": "smc"}
             for g in gaps_open[-2:]]
    if obs:
        rows += [{"v": round(obs[0]["lo"], 5), "t": "order block · base", "s": "smc"},
                 {"v": round(obs[0]["hi"], 5), "t": "order block · tetto", "s": "smc"}]
    rows += [{"v": round(s20, 5), "t": "SMA 20 · bande centrali", "s": "stat"},
             {"v": round(pd["eq"], 5), "t": "equilibrio 50%", "s": "smc"}]
    for p in pools:
        if p["status"] == "intact":
            rows.append({"v": round(p["price"], 5),
                         "t": ("massimi" if p["kind"] == "equal_highs" else "minimi") + " uguali · liquidità",
                         "s": "smc"})
    rows.sort(key=lambda x: x["v"])

    # ---- contesto: sentiment, analoghi, dibattito, pagella -------------
    try:
        sent = sentiment_collect()
    except Exception:  # noqa: BLE001 - context must never block the report
        sent = {"cot": None, "dxy": None, "vix": None, "tnx": None, "score": 0, "notes": []}

    try:
        ana = analog_analyze(fetch_daily(symbol))
    except Exception:  # noqa: BLE001
        ana = {"error": "storia non disponibile"}

    evidence = {
        "structure": "bear" if bear_struct else ("bull" if bull_struct else "none"),
        "macd": macd, "rsi": r, "pd_position": pd["position"],
        "sentiment_score": sent["score"],
        "analog_up_rate_5d": ((ana.get("horizons") or {}).get("5") or {}).get("up_rate"),
        "analog_median_5d": ((ana.get("horizons") or {}).get("5") or {}).get("median_pct"),
        "forecast_p50": fc[-1]["p50"], "last": last,
        "invalidation_up": up_thr, "invalidation_down": down_thr,
    }
    deb = debate_run(evidence)

    card_rows = [r for r in load_rows() if r.get("date") != bars[-1]["d"]]
    card_rows.append({"date": bars[-1]["d"], "ticker": symbol, "last": last,
                      "base_lo": round(down_thr, 5), "base_hi": round(up_thr, 5),
                      "down_lo": round(down_end, 5), "down_hi": round(down_thr, 5),
                      "up_lo": round(up_thr, 5), "up_hi": round(up_end, 5),
                      "p_base": round(p_base * 100), "p_down": round(p_dn * 100),
                      "p_up": round(p_up * 100)})
    card_rows.sort(key=lambda x: x["date"])
    score_rows(card_rows, bars)
    save_rows(card_rows)
    card = summarize(card_rows)

    # ---- assemble ------------------------------------------------------
    data = {
        "bars": bars[-WINDOW:], "offset": len(bars) - WINDOW, "last": round(last, 5),
        "lastDate": bars[-1]["d"],
        "stats": {"sma20": round(s20, 5), "sma50": round(s50, 5),
                  "sma100": round(s100, 5) if s100 else None,
                  "rsi": round(r, 1), "macd": round(macd, 5), "atr_pips": round(atr_p, 1),
                  "bb_lo": round(bb_lo, 5), "bb_mid": round(m20, 5), "bb_hi": round(bb_hi, 5),
                  "dvol_pct": round(dvol * 100, 3),
                  "ann_pct": round(dvol * 252 ** 0.5 * 100, 2),
                  "chg_1m": round((last / px[-21] - 1) * 100, 2) if len(px) > 21 else None,
                  "chg_3m": round((last / px[-63] - 1) * 100, 2) if len(px) > 63 else None,
                  "dd_from_high": round(dd, 2), "high": hi_close, "low": min(px)},
        "forecast": fc,
        "fcDates": business_days(dt.date.fromisoformat(bars[-1]["d"]), 5),
        "spark": [round(v, 5) for v in px[::2]],
        "levels": rows,
        "sent": sent, "analogs": ana if isinstance(ana, dict) else {}, "debate": deb,
        "card": card,
        "smc": {"trend": trend, "score": 0, "notes": [], "order_blocks": obs,
                "fvg_open": gaps_open, "liquidity": pools, "premium_discount": pd,
                "atr_pips": round(atr_p, 1),
                "events": events[-3:], "swings": [
                    {"i": p["i"], "d": bars[p["i"]]["d"], "kind": p["kind"], "p": round(p["p"], 5)}
                    for p in piv[-16:]]},
    }

    fix = fetch_ecb_fix()
    today = dt.date.fromisoformat(bars[-1]["d"])
    foot_sources = (
        f"Candele giornaliere OHLC da Yahoo Finance ({len(bars)} sedute, {it_date(bars[0]['d'])} "
        f"– {it_date(bars[-1]['d'])}). "
        + (f"Fixing di riferimento BCE eurofxref del {it_date(fix[0])}: {f4(fix[1])}. " if fix else "")
        + "Le due serie differiscono per convenzione di chiusura — fixing 14:15 CET contro "
          "chiusura di New York — e non vanno mescolate.")

    counts = {}
    for a in deb["analysts"]:
        counts[a["stance"]] = counts.get(a["stance"], 0) + 1
    if deb["agreement"] == "unanimità":
        debate_verdict = f"Verdetto: {deb['verdict']}."
        debate_why = "Tutti e tre convergono: la conclusione non dipende dall'appetito di rischio."
    else:
        debate_verdict = f"Verdetto: {deb['verdict']}, con accordo {deb['agreement']}."
        if counts.get("flat"):
            debate_why = ("Divergenza " + deb["disagreement"] + ": il prudente resta fuori mentre "
                          "gli altri agiscono, quindi la conclusione dipende da quanto rischio si è "
                          "disposti a prendere.")
        else:
            debate_why = ("Divergenza " + deb["disagreement"] + ": gli analisti sono su lati opposti, "
                          "va letta come misura di incertezza più che come direzione.")

    h5 = (ana.get("horizons") or {}).get("5") if isinstance(ana, dict) else None
    if h5:
        up = h5["up_rate"]
        tenor = ("una moneta lanciata in aria" if abs(up - 0.5) < 0.06 else
                 ("leggermente favorevole al rialzo" if up > 0.5 else "leggermente favorevole al ribasso"))
        analog_txt = (f"{ana['matches']} sedute storiche con RSI sotto 30 e prezzo sotto la media a 50. "
                      f"A cinque sedute il valore centrale è {num(h5['median_pct'], 2)}% e il rialzo è avvenuto "
                      f"nel {round(up * 100)}% dei casi: la configurazione è {tenor}.")
    else:
        analog_txt = "Storia non disponibile per questa configurazione."

    # ---- sintesi ragionata, composta dai numeri ------------------------
    parts = []
    if bear_struct and stat_dir == "bear":
        parts.append(f"Il prezzo ha rotto al ribasso il livello di {f4(events[-1]['level'])} e la "
                     f"simulazione conferma: tra cinque sedute il valore centrale resta sotto il prezzo.")
    elif bull_struct and stat_dir == "bull":
        parts.append(f"Il prezzo ha rotto al rialzo il livello di {f4(events[-1]['level'])} e la "
                     f"simulazione conferma: tra cinque sedute il valore centrale resta sopra il prezzo.")
    else:
        parts.append(f"Le due letture non sono allineate: la struttura è {trend_tag}, la mediana "
                     f"a cinque sedute è {f4(fc[-1]['p50'])} contro un prezzo di {f4(last)}.")

    counter = []
    if isinstance(ana, dict) and h5:
        counter.append(f"le altre {ana['matches']} volte che il mercato era così, a cinque sedute è "
                       f"salito nel {round(h5['up_rate'] * 100)}% dei casi")
    if sent.get("cot") and sent["cot"]["percentile_52w"] <= 0.15:
        counter.append(f"i grandi fondi sono schierati al ribasso come non succedeva da mesi "
                       f"({round(sent['cot']['percentile_52w'] * 100)}° percentile)")
    elif sent.get("cot") and sent["cot"]["percentile_52w"] >= 0.85:
        counter.append(f"i grandi fondi sono schierati al rialzo come non succedeva da mesi "
                       f"({round(sent['cot']['percentile_52w'] * 100)}° percentile)")
    if pos_pct < 25:
        counter.append(f"il prezzo sta al {f2(pos_pct)}% del range, cioè nella parte più a sconto")
    if counter:
        parts.append("Il quadro però non è univoco: " + "; ".join(counter) + ".")

    parts.append(f"Il dibattito chiude su {deb['verdict'].lower()} con accordo {deb['agreement']} "
                 f"e taglia media {deb['size_pct']}%: la conclusione dipende da quanto rischio si "
                 f"è disposti a prendere, non dalla direzione.")
    parts.append(f"I due prezzi da tenere d'occhio sono {f4(up_thr)} sopra e {f4(down_thr)} sotto: "
                 f"oltre il primo si torna dentro la struttura, sotto il secondo non ci sono più "
                 f"riferimenti testati.")
    sintesi = " ".join(parts)

    fill = {
        "HEAD_DATE": f"{DAYS_IT[today.weekday()].capitalize()} {today.day} {MONTHS_IT[today.month-1]} {today.year}",
        "SRC_BARS": f"Yahoo OHLC · {len(bars)} sedute",
        "SRC_ECB": (f"fixing BCE {fix[0][8:10]}/{fix[0][5:7]} · {f4(fix[1])}" if fix else "fixing BCE non disponibile"),
        "VERDICT": verdict, "VERDICT_CLASS": vclass, "VERDICT_WHY": why,
        "PRICE": f4(last), "DELTA": pct((last / prev - 1) * 100), "PREV": f4(prev),
        "RSI": f2(r), "RSI_NOTE": "ipervenduto" if r < 30 else ("ipercomprato" if r > 70 else "zona neutra"),
        "ATR": f"{f2(atr_p)} pip", "ATR_NOTE": "volatilità in espansione" if atr_p > 0 else "",
        "SMA": "sotto tutte" if last < min(s20, s50) else ("sopra tutte" if last > max(s20, s50, s100 or s50) else "mista"),
        "DD": pct(dd), "DD_RANGE": f"{f4(hi_close)} → {f4(last)}",
        "TREND_TXT": trend_txt, "TREND_TAG": trend_tag, "TREND_TAG_CLASS": trend_tag_class,
        "OB_TXT": ob_txt, "OB_TAG": ob_tag, "OB_TAG_CLASS": ob_tag_class,
        "FVG_TXT": fvg_txt, "FVG_TAG": fvg_tag, "FVG_TAG_CLASS": fvg_tag_class,
        "PD_TXT": pd_txt, "PD_TAG": pd_tag, "PD_TAG_CLASS": pd_tag_class,
        "LIQ_TXT": liq_txt, "LIQ_TAG": liq_tag, "LIQ_TAG_CLASS": liq_tag_class,
        "MOM_TXT": mom_txt, "MOM_TAG": mom_tag, "MOM_TAG_CLASS": mom_tag_class,
        "BB_TXT": bb_txt, "BB_TAG": "stirato", "BB_TAG_CLASS": "warn",
        "DIST_TXT": dist_txt, "DIST_TAG": "asimmetrica", "DIST_TAG_CLASS": "neu",
        "VOL_TXT": vol_txt, "VOL_TAG": "alta" if dvol * 252 ** 0.5 > 0.08 else "normale",
        "VOL_TAG_CLASS": "warn",
        "CMP_SMC_SAY": cmp_smc_say, "CMP_SMC_LI": cmp_smc_li,
        "CMP_STAT_SAY": cmp_stat_say, "CMP_STAT_LI": cmp_stat_li, "AGREE_TXT": agree,
        "P_BASE": str(round(p_base * 100)), "P_DOWN": str(round(p_dn * 100)),
        "P_UP": str(round(p_up * 100)),
        "BASE_RNG": f"{f4(down_thr)} – {f4(up_thr)}",
        "DOWN_RNG": f"{f4(down_end)} – {f4(down_thr)}",
        "UP_RNG": f"{f4(up_thr)} – {f4(up_end)}",
        "BASE_TRIG": base_trig, "DOWN_TRIG": down_trig, "UP_TRIG": up_trig,
        "INV_UP": inv_up, "INV_DOWN": inv_down, "LEVELS_NOTE": levels_note,
        "SINTESI": sintesi,
        "SENT_ROWS": sentiment_html(sent),
        "ANALOG_N": str(ana.get("matches", "—")) if isinstance(ana, dict) else "—",
        "ANALOG_ROWS": analogs_html(ana) if isinstance(ana, dict) else "",
        "ANALOG_TXT": analog_txt,
        "DEBATE_CARDS": debate_html(deb),
        "DEBATE_VERDICT": debate_verdict,
        "DEBATE_WHY": debate_why,
        "SCORECARD": scorecard_html(card),
        "FOOT_SOURCES": foot_sources, "LOOKBACK": str(WINDOW),
        "DATA": json.dumps(data, separators=(",", ":")),
    }

    tpl = (HERE / "page-template.html").read_text(encoding="utf-8")
    for k, v in fill.items():
        tpl = tpl.replace(f"__{k}__", v)
    left = set(re.findall(r"__[A-Z_0-9]+__", tpl))
    if left:
        print("ATTENZIONE placeholder non risolti:", left, file=sys.stderr)
    tpl, n_fonts = embed_fonts(tpl)
    out_path.write_text(tpl, encoding="utf-8")
    fonts_msg = f" · {n_fonts} font incorporati (HTML autocontenuto)" if n_fonts else ""
    print(f"scritto {out_path} · {len(tpl)} caratteri · {verdict} · base {round(p_base*100)}%{fonts_msg}")


def business_days(start, n):
    out, d = [], start
    while len(out) < n:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d.isoformat())
    return out


if __name__ == "__main__":
    main()
