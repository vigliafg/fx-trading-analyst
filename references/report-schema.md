# Report schema

Six sections, in this order. A trader comparing two days reads positionally, so
keep the headings and their order even when a section is thin.

---

## 1. Verdict

The whole report compressed to what fits on a phone screen.

```
Lettura combinata
Ribassista                          <- one word, coloured by direction
Le due tecniche concordano: struttura di mercato ribassista e
distribuzione statistica inclinata verso il basso.        <- one sentence

1,09158   −0,56%   vs chiusura precedente 1,09715

RSI 14 24,3 | ATR 14 72,5 pip | medie: sotto tutte | dal massimo −7,61%
```

Then a nine-month sparkline. No axes, no grid — it is a shape, not a chart.

## 2. Struttura (SMC)

Candle chart of 25-35 sessions with order block, fair value gaps, liquidity
pools and the equilibrium line. Under it, a reading block:

| Row | Content |
|---|---|
| Trend | count of consecutive BOS, the last one with its date and level |
| Order block | the zone, its origin date, and whether price has returned |
| Squilibri | how many gaps are open, direction, the most recent with size in pips |
| Prezzo | position in the range as %, and where the equilibrium sits |
| Liquidità | pools above and below, and what is absent below |

## 3. Statistica

Fan chart: last 20 sessions plus 5 forecast sessions. Under it:

| Row | Content |
|---|---|
| Momentum | RSI, MACD, whether the histogram is widening |
| Bande | Bollinger lower/mid, distance from price |
| Distribuzione | median at 5 sessions, the 5-95% band |
| Volatilità | ATR in pips, annualized %, and whether the regime is high |

## 4. Le due letture a confronto

Two cards — one per engine — each with a one-line thesis and three bullets, then
one paragraph. The paragraph is the point: say plainly where they agree and
where they diverge. "Concordano sulla direzione, divergono sul timing" is the
most common and most useful outcome; a report that says only "both bearish" has
not done its job, because it leaves out that neither engine thinks *now* is the
entry.

## 5. Scenari

Three rows. Ranges must coincide with levels already named elsewhere in the
report — never introduce a new number here. Probabilities sum to 100.

| Scenario | Range | Prob | Trigger |
|---|---|---|---|
| Base · compressione | 1,0884 – 1,0959 | 71% | stays between the range low and the order block |
| Ribasso · continuazione | 1,0820 – 1,0884 | 22% | close below the range low |
| Rialzo · ritorno all'order block | 1,0959 – 1,1020 | 7% | bounce that fills today's gap |

## 6. Livelli, invalidazione, metodo

**Livelli** — one table, both engines:

| Livello | Tipo | Fonte | Pip | ATR |
|---|---|---|---|---|
| 1,0743 | fondo banda 90% · 5 sedute | STAT | −173 | −2,4 |
| 1,0884 | minimo di range (30 sedute) | SMC | −32 | −0,4 |
| 1,0922 | fair value gap · base | SMC | +6 | +0,1 |
| 1,0916 | prezzo attuale | — | 0 | 0,0 |
| 1,0959 | fair value gap · tetto | SMC | +43 | +0,6 |
| 1,0956 | order block · base | SMC | +41 | +0,6 |
| 1,1273 | massimi uguali · liquidità | SMC | +357 | +4,9 |

**Invalidazione** — one paragraph per direction, naming the exact close that
flips the read.

**Metodo** — sources with their conventions, the SMC rules actually used, the
bootstrap parameters, the three-line risk note. No more.
