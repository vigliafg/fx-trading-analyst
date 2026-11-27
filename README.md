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

Il report finale (`eur-usd-brief.html`) è una pagina singola con verdetto, struttura SMC, statistica, confronto tra le due letture, scenari con probabilità e tabella livelli.

## Installazione

```bash
git clone https://github.com/vigliafg/fx-trading-analyst.git ~/.claude/skills/fx-trading-analyst
```

Dipendenze: **Python 3.10+ solo stdlib** (`urllib`, `json`, `csv`, `statistics`) e `curl`. Nessun pacchetto esterno.
Facoltativa: la CLI `claude` (Claude Code), solo per il passo di revisione della pipeline automatica descritto più sotto.

## Uso

A mano, con Claude Code:

```
/fx-trading-analyst
grafico previsionale della giornata
analisi SMC EUR/USD
```

Oppure direttamente da terminale — `build_report.py` esegue l'intera pipeline (fetch dati → indicatori → SMC → bootstrap → sentiment/analogs/debate/scorecard → pagina):

```bash
python3 -I references/build_report.py --pair EURUSD=X
python3 -I references/build_report.py --help   # opzioni
```

### Output

| File | Percorso |
|---|---|
| Report HTML | `~/eur-usd-brief.html` (personalizzabile con `--out`) — autocontenuto: grafici SVG inline e font IBM Plex incorporati in base64, nessuna dipendenza esterna |
| Storico scenari | `~/.local/share/fx-report/scenarios.csv` |

Aprili nel browser, oppure servili in rete locale:

```bash
python3 -m http.server 8765 -d ~   # poi http://localhost:8765/eur-usd-brief.html
```

## Automazione giornaliera (opzionale)

La pipeline usata in produzione è inclusa in `scripts/` e `units/`:

- `scripts/fx-daily-report.sh` — lancia il builder, poi (se presente la CLI `claude`) fa riscrivere solo la sintesi (max 130 parole, integrando le notizie delle 48h via RSS) e verifica che nessuna frase contraddica i numeri della pagina. Log in `~/.local/share/fx-report/daily.log`.
- `scripts/fx-send-saved.py` — se Telegram è configurato (vedi sotto), invia l'HTML ai "Messaggi salvati" dell'account, come documento non compresso con caption data + verdetto.
- `units/fx-report.service` + `units/fx-report.timer` — timer systemd utente, ogni giorno alle 16:30.

Installazione del timer:

```bash
mkdir -p ~/bin ~/.config/systemd/user
cp scripts/fx-daily-report.sh scripts/fx-send-saved.py ~/bin/
cp units/fx-report.* ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now fx-report.timer
```

### Invio Telegram (opzionale)

`fx-send-saved.py` usa Telethon (da installare a parte, es. in un venv) e legge le
credenziali da variabili d'ambiente o da file in `~/.config/fx-report/`:

| Variabile | Significato | File alternativo |
|---|---|---|
| `FX_TELEGRAM_SESSION` | percorso della sessione Telethon | `~/.config/fx-report/telegram.session` |
| `FX_TG_API_ID` | api_id dell'account | `~/.config/fx-report/api-id.txt` |
| `FX_TG_API_HASH` | api_hash dell'account | `~/.config/fx-report/api-hash.txt` |

Per un venv dedicato, `scripts/fx-daily-report.sh` sorga opzionalmente
`~/.config/fx-report/env` (file locale, non nel repo), dove impostare ad esempio
`FX_PYTHON=/percorso/venv/bin/python` oltre alle variabili sopra. Senza
configurazione il passo di invio viene semplicemente saltato.

Senza la CLI `claude` il timer funziona lo stesso: ottieni il report generato dal builder, solo senza la sintesi ragionata e la verifica di coerenza.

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
