#!/usr/bin/env bash
# Report previsionale giornaliero EUR/USD.
#   1) build_report.py calcola tutto e scrive la pagina (sempre)
#   2) Claude riscrive solo la sintesi, con il tono delle notizie, e verifica la coerenza
set -uo pipefail
export PATH="$HOME/.local/bin:$PATH"
LOG="$HOME/.local/share/fx-report/daily.log"
BUILD="$HOME/.claude/skills/fx-trading-analyst/references/build_report.py"
mkdir -p "$(dirname "$LOG")"
cd "$HOME" || exit 1
{
  echo "=== $(date -Is) ==="
  python3 -I "$BUILD" 2>&1
  echo "builder_exit=$?"
  [ -s "$HOME/eur-usd-brief.html" ] || { echo "pagina non generata"; exit 1; }
  timeout 1500 claude -p "Il file ~/eur-usd-brief.html è appena stato generato. Due compiti, niente altro.
(1) Sintesi: sostituisci il contenuto del div id=\"sintesi-body\" con una sintesi ragionata di massimo 130 parole, in italiano, che integri anche il tono delle notizie delle ultime 48 ore su EUR/USD (puoi leggerle con curl su un feed RSS, per esempio Google News). Deve nominare esplicitamente il dato che contraddice la tesi principale, e se le notizie sono irrilevanti dillo.
(2) Verifica: controlla che le frasi delle sezioni 'Cosa dice la struttura', 'Lettura statistica', 'Il dibattito' e 'Scenari per la seduta' non contraddicano i numeri presenti nella pagina. Correggi solo le frasi contraddittorie.
Non toccare valori numerici, non toccare i grafici, non riscrivere la pagina, non rieseguire il generatore, non chiedere conferme." \
    --permission-mode acceptEdits \
    --allowedTools "Bash(python3:*)" "Bash(curl:*)" "Read" "Write" "Edit" "Grep" 2>&1
  echo "review_exit=$?"
  # 3) invia l'HTML autocontenuto ai "Messaggi salvati" di Telegram (se configurato)
  #    Configurazione locale opzionale, non nel repo: ~/.config/fx-report/env
  [ -f "$HOME/.config/fx-report/env" ] && . "$HOME/.config/fx-report/env"
  PY_SEND="${FX_PYTHON:-python3}"
  if "$PY_SEND" -c "import telethon" 2>/dev/null && [ -s "$HOME/eur-usd-brief.html" ]; then
    "$PY_SEND" "$HOME/bin/fx-send-saved.py" 2>&1
    echo "send_exit=$?"
  else
    echo "send_skip=telethon o report non disponibili"
  fi
} >> "$LOG" 2>&1
