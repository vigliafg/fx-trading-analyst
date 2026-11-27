# fx-trading-analyst

Skill per [Claude Code](https://claude.com/claude-code) / agenti compatibili: genera un **report previsionale giornaliero FX** (default EUR/USD, qualsiasi coppia su richiesta) combinando due motori indipendenti sugli stessi candle:

1. **Smart Money Concepts** — struttura di mercato, order block, fair value gap, pool di liquidità, premium/discount.
2. **Analisi tecnico-statistica** — SMA/RSI/MACD/ATR/Bollinger + bootstrap dei rendimenti storici (100k+ percorsi, bande p5–p95 a 5 sedute).

Più quattro moduli di contesto deterministici:

| Modulo | Domanda |
|---|---|
| `sentiment.py` | posizionamento CFTC COT, DXY, VIX, US10Y |
| `analogs.py` | cosa è successo le altre volte che il mercato era così (10 anni di storico) |
| `debate.py` | tre pesature (prudente/neutrale/aggressiva): il disaccordo è l'output |
| `scorecard.py` | registra gli scenari e li valuta contro il close reale (self-score) |

Il report finale (`eur-usd-brief.html` + grafico) è una pagina singola con verdetto, struttura SMC, statistica, confronto tra le due letture, scenari con probabilità e tabella livelli.

## Installazione

```bash
git clone https://github.com/vigliafg/fx-trading-analyst.git ~/.claude/skills/fx-trading-analyst
```

Dipendenze: Python 3.10+ solo stdlib (`urllib`, `json`, `csv`, `statistics`). Nessun pacchetto esterno.

## Uso

A mano, con Claude Code:

```
/fx-trading-analyst
grafico previsionale della giornata
analisi SMC EUR/USD
```

Oppure in pipeline automatica — `build_report.py` esegue l'intera pipeline e scrive la pagina:

```bash
python3 -I references/build_report.py --pair EURUSD=X
```

Esempio di orchestrazione giornaliera (`fx-daily-report.sh`): un timer systemd lancia il builder, poi un agente riscrive solo la sintesi (max 130 parole, integrando le notizie delle 48h via RSS) e verifica che il testo non contraddica i numeri della pagina.

## Regole del metodo

- **Mai inventare un prezzo**: ogni numero traccia a una serie scaricata (Yahoo Finance OHLC, fixing ECB) o ad aritmetica su di essa.
- **Scenario, mai consiglio**: niente buy/sell, solo livelli, probabilità e invalidazioni.
- **Sempre distribuzione, mai previsione a punto.**
- **La sintesi nomina il dato che contraddice la tesi principale** — o dice cosa lo farebbe.
- **Convenzioni dichiarate**: il fixing ECB (14:15 CET) e il close di New York differiscono anche di 30 pip; mai mescolarli in un confronto.

## Limiti noti (dichiarati nel report)

Il motore statistico è un'estrapolazione dei rendimenti passati; l'SMC è un insieme di convenzioni di disegno. Nessuno dei due sa nulla di una decisione sui tassi, un intervento o un headline non ancora stampato.

## Licenza

MIT
