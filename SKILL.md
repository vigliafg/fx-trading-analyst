---
name: fx-trading-analyst
description: Produce a daily FX / forex forecast briefing for a currency pair (EUR/USD first, any pair on request) combining two engines — Smart Money Concepts (market structure, order blocks, fair value gaps, liquidity, premium/discount) and technical-statistical analysis (moving averages, RSI, MACD, ATR, bootstrap forecast band) — with a supporting chart for each. Use whenever the user asks for the day's forecast, a morning market briefing, a predictive chart, an outlook, technical analysis, SMC or Smart Money analysis, order blocks, support/resistance levels, or a trading report for a currency pair, an index or a metal — in English or Italian, e.g. "grafico previsionale della giornata", "report previsionale di oggi", "analisi giornaliera EUR/USD", "previsioni forex di stamattina", "analisi SMC", "order block EUR/USD", "come chiude oggi l'euro dollaro", "daily FX brief", "forecast for today".
---

# FX Trading Analyst

Two independent readings of the same candles, then one verdict:

1. **SMC** — where the market structure is, which zones are still open, and
   whether price sits in the expensive or discounted half of its range.
2. **Statistica** — where price sits against its own history, its momentum, and
   the distribution of the next five sessions.

The deliverable is a dated, sourced report that says where they agree and where
they do not. A prediction is not the product; a ranked set of scenarios is.

## Invocation

Any of these should run the skill with no further clarification:

- `/fx-trading-analyst` — explicit, most reliable.
- "grafico previsionale della giornata odierna" (pair defaults to **EUR/USD**)
- "report previsionale di oggi", "previsioni di stamattina", "analisi giornaliera"
- "analisi SMC", "order block", "fair value gap", "struttura di mercato"
- the pair named in any form: EUR/USD, eur-usd, euro dollaro, cambio euro

When no pair is named, assume **EUR/USD** and say so in the header. When no date
is named, assume today. Never ask a clarifying question first — run with the
defaults and let the user redirect.

Default deliverable: `~/eur-usd-brief.html` (pair slug in the name for others).
The page is **self-contained**: charts are inline SVG and the IBM Plex fonts are
embedded as base64 data URIs (`embed_fonts()` in `build_report.py`) — no external
requests, renders identically offline. If the font fetch fails the report keeps
the Google Fonts `<link>` tags and warns on stderr. If the local static server is
running on port 8765, the report is reachable at `http://localhost:8765/` —
mention the URL and remind the user to reload.

Every report file starts with `<meta charset="utf-8">`: these pages use the
minus sign, the middle dot and accented Italian, and a page opened without the
declaration renders them as mojibake.

## Hard rules

1. **Never invent a price.** Every number traces to a fetched series or to
   arithmetic on it. If the fetch fails, say so — never fall back on remembered
   rates.
2. **Stamp the data and its convention.** Daily bars have at least two
   legitimate "close" times (ECB 14:15 CET fix, New York close). They differ by
   tens of pips. Name the series each number comes from and never mix them
   inside one comparison.
3. **Frame as scenarios, never as advice.** No "buy", "sell", "enter here", no
   position sizing, no stop-loss recommendations. Levels, probabilities,
   invalidations.
4. **Show the uncertainty.** Always ship a distribution, never a point forecast.
5. **Generate prose and charts from one computed object.** If the text says the
   equilibrium is 1,1080, the chart draws the line at 1,1080.
6. **State the model's blind spots.** The statistical engine is an extrapolation
   of past returns; SMC is a set of drawing conventions. Neither knows about a
   rate decision, an intervention or a headline not yet printed.

## Step 1 — get the data

Need **OHLC daily bars** (SMC needs highs and lows; closes alone are not
enough) plus the **official fix** as the reference number.

```bash
# OHLC daily bars — no key. Quote the symbol: EURUSD=X
curl -sL -m 20 -A "Mozilla/5.0" \
  "https://query1.finance.yahoo.com/v8/finance/chart/EURUSD%3DX?interval=1d&range=9mo" -o /tmp/fx/ohlc.json

# Official ECB reference rate (the number to quote as "il fixing")
curl -sL -m 15 https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml -o /tmp/fx/ecb.xml

# Same series as JSON, handy for cross-checks
curl -sL -m 20 "https://api.frankfurter.dev/v1/2026-05-01..2026-11-24?base=EUR&symbols=USD"
```

Settled practice:

| Source | Gives | Use it for |
|---|---|---|
| Yahoo `EURUSD=X` daily | OHLC + volume, ~196 bars | candles, SMC, indicators, forecast |
| ECB eurofxref | one daily fix at 14:15 CET | the official reference quote |
| frankfurter.dev | ECB fixes as JSON | cross-check, long history |

**Yahoo's daily `open` for FX pairs is degenerate.** It carries the previous
close, so every candle has a body of about 1 pip: the chart reads as a row of
lines or doji, not as candlesticks. Aggregate `interval=1h` bars into daily
candles to get the true session open — bodies of ~25 pips, which is what
`references/build_report.py` does. If the hourly feed fails, the daily endpoint
is a fallback for closes and ranges, but not for candlestick bodies.

`stooq.com` returns an anti-bot challenge page to `curl` — do not rely on it.
If Yahoo fails, ask the user for a CSV instead of substituting an approximate
series.

**The two conventions.** On 23/11/2026 the ECB fix was 1,0939 while the New York
daily close was 1,09715: 32 pips apart, both correct. Pick one series for the
analysis (Yahoo, so the candles are coherent), quote the ECB fix in the header
as the official reference, and say in the footer that they differ by convention.

## Step 2 — indicators

Script it; never eyeball. Minimum set, all from the close series:
SMA 5/20/50/100, RSI(14) Wilder, MACD(12,26), Bollinger(20,2σ), ATR(14),
realized and annualized volatility, drawdown from the window high, 1m/3m change.
`references/indicators.py` implements all of them.

## Step 3 — SMC structure

`references/smc.py` computes the whole read from OHLC:

```bash
python3 -I references/smc.py /tmp/fx/ohlc.json --lookback 30
```

| Concept | Rule used (state it in the report — SMC has no canonical definition) |
|---|---|
| Pivot | fractal: a high/low that exceeds the 2 bars on each side |
| BOS / CHoCH | a **close** beyond the last confirmed swing high/low; BOS with the trend, CHoCH against it |
| Order block | last opposite-coloured candle within 12 bars before the breaking close; zone = its full range |
| Fair value gap | three-candle imbalance: `low[i] > high[i-2]` (bull) or `high[i] < low[i-2]` (bear), still unfilled |
| Liquidity | swing highs (lows) within 0.25 ATR of each other form an equal-highs (equal-lows) pool; a pool of lows above price is already swept |
| Premium / discount | 50% of the lookback window's high-low range; above is premium, below is discount |

Then read it, don't just list it:

- **Direction** comes from the structure (last BOS/CHoCH), not from the last candle.
- **Where to act** comes from the open zone nearest price — an untested order
  block or an unfilled gap.
- **Whether it is worth acting at all** comes from premium/discount. A bearish
  structure with price at 5% of its range is a poor place to sell; the structure
  wants a return to the block first.
- **Asymmetry**: check both sides for liquidity pools. No pool below price means
  no obvious target underneath — say that rather than inventing a level.

Keep `--lookback` equal to the number of bars in the chart. If the analysis uses
a 30-bar range and the chart draws 60 bars, the equilibrium line will not be
where the text says it is.

## Step 4 — distribution

Bootstrap the historical daily returns forward, 1..5 sessions, 100k+ paths.
Report p5/p25/p50/p75/p95 and P(close above today's level). This is
unconditional: it understates continuation in a strong trend and understates
mean reversion at an RSI extreme. Say which way you think the bias runs, and why.

## Step 5 — context: positioning, precedents, debate

Four more engines, all deterministic, all in `references/`:

| Module | Question it answers | Source |
|---|---|---|
| `sentiment.py` | what are other participants doing? | CFTC COT (Socrata API), DXY, VIX, US10Y |
| `analogs.py` | what happened the other times the market looked like this? | 10 years of daily bars |
| `debate.py` | how much does the conclusion depend on risk appetite? | the evidence above |
| `scorecard.py` | was the last report right? | its own history |

**Sentiment is quantitative only.** Net non-commercial positioning and its
percentile, the dollar index, VIX, the 10-year yield. A headline-tone reading is
a different thing: label it as such and never let it move a probability.

**Analogues are the strongest counterweight to a trend.** The state is coarse on
purpose (RSI bucket, above/below SMA50, distance from the 20-day low in ATR).
Report n, median, the interquartile range and the up-rate. If the sample is under
30, widen the tolerance and say the sample is thin.

**The debate is three weighting functions, not three opinions.** Prudent demands
three confirmations and weights drawdown and positioning; neutral takes two of
three; aggressive follows structure and momentum and ignores the position in the
range. Their disagreement is the output: unanimity means the read does not
depend on risk appetite, divergence means it does. Never present the three as
independent sources — they read the same numbers.

**The scorecard is what makes the rest trustworthy.** Every run appends its
bands to `~/.local/share/fx-report/scenarios.csv`; the next run scores them
against the realised close. Below 20 scored sessions say the sample is too small
rather than quoting an accuracy.

**Synthesis.** One paragraph, generated from the numbers, that must name the
datum contradicting the main thesis. If nothing contradicts it, say what would.

## Step 6 — levels

One table, both engines, no duplicates. Columns: level · type · **source**
(SMC / STAT) · distance in pips · distance in ATR. Sort by distance from price.
Express every distance in ATR as well as pips: a 30-pip level is noise on a
72-pip ATR day.

## Step 7 — the report

Six sections, in this order. The reader must reach a verdict in ten seconds and
the evidence in ninety.

1. **Verdict** — one word (Ribassista / Rialzista / Neutrale) plus one sentence
   saying whether the two engines agree, then price and the four numbers that
   matter. A slim nine-month sparkline belongs here, not a full chart.
2. **Struttura (SMC)** — candle chart + a reading block of 4-6 rows
   (trend, order block, gaps, premium/discount, liquidity).
3. **Statistica** — fan chart + 3-5 rows (momentum, bands, distribution,
   volatility).
4. **Le due letture a confronto** — two cards, then one paragraph on agreement
   and divergence. This is the section that makes the report worth reading:
   "concordano sulla direzione, divergono sul timing" is a finding, not filler.
5. **Scenari** — three rows, ranges tied to the levels already named, each with
   its trigger. Probabilities sum to 100.
6. **Livelli, invalidazione, metodo** — the unified table, what flips the read,
   sources and limitations.

## Step 8 — the charts

Two charts, one per engine, plus the hero sparkline. Load the `dataviz` skill
first if available (an internal style-guide skill, not shipped in this
repository — the charts and the page work without it; the template already
carries its own design tokens).

- **SMC chart**: 25-35 candles, not more. At 60 bars every actionable zone
  collapses into a strip at the bottom of the plot and the annotation labels
  collide — that is the failure mode to avoid.
- Zones behind the marks; labels above them with a surface-coloured halo
  (`paint-order: stroke`) so text survives crossing a candle.
- Tag zones briefly on the chart (`OB`, `BOS`) and keep the numbers in the table
  below. A full "ORDER BLOCK 1,0956–1,1012" label at the right edge collides
  with the last candles and the other zones.
- **Fan chart**: last 20 sessions plus 5 forecast, median dashed, 50% and 90%
  bands, end labels for p5/p50/p95.
- One y-axis per chart. Responsive: redraw on resize with the real pixel width
  so type keeps its size on a phone.
- Both themes, tokens only.

## Pitfalls

- Comparing an ECB fix to a New York close and calling it a daily change.
- Reading SMC as support/resistance. An order block is a zone where a break
  originated, not a floor.
- Drawing 60 candles and 4 zones in the same 300 px band.
- Building candles from Yahoo's daily open: 1-pip bodies, a chart that reads as
  lines, and an SMC read computed on the wrong intraday extremes.
- Keeping a running extreme as the structure reference instead of the last
  confirmed swing: in a trend the level never gets broken and no BOS is ever
  registered after the first leg.
- Letting the equilibrium line fall off the chart because the analysis lookback
  and the drawn window differ.
- Quoting pips without the convention (EUR/USD: 0.0001) or ATR without the window.
- Publishing a horizon longer than the data supports.
- Treating an oversold reading as a buy signal — it is a probability tilt.
- Numbers that drift between prose, table and chart.

## Reference files

- `references/smc.py` — SMC engine: pivots, BOS/CHoCH, order blocks, FVG, liquidity, premium/discount.
- `references/sentiment.py` — COT positioning, DXY, VIX, US10Y.
- `references/analogs.py` — conditional forward returns for the current state.
- `references/debate.py` — prudent / neutral / aggressive weighting + verdict.
- `references/scorecard.py` — records scenarios, scores them against reality.
- `references/build_report.py` — the whole pipeline, writes the page.
- `references/page-template.html` — the page the builder fills.
- `references/indicators.py` — indicators + bootstrap, reads the frankfurter JSON.
- `references/report-schema.md` — section-by-section spec with a filled example.
