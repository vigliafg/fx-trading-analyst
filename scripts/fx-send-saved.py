#!/usr/bin/env python3
"""Invia il report FX autocontenuto ai "Messaggi salvati" di Telegram.

Usa una sessione Telethon esistente. Configurazione (variabili d'ambiente,
oppure file con i valori nei percorsi di default sotto ~/.config/fx-report/):

    FX_TELEGRAM_SESSION   sessione Telethon   (default ~/.config/fx-report/telegram.session)
    FX_TG_API_ID          api_id              (default ~/.config/fx-report/api-id.txt)
    FX_TG_API_HASH        api_hash            (default ~/.config/fx-report/api-hash.txt)

Da lanciare dopo build_report.py (+ eventuale revisione), quando l'HTML è definitivo.

    python3 fx-send-saved.py [--file PATH] [--dry-run]

Exit 0 = inviato (o dry-run ok), 1 = fallimento.
"""
import argparse
import datetime as dt
import os
import re
import sys
from pathlib import Path

CFG_DIR = "~/.config/fx-report"


def cred(env_name: str, default_path: str) -> str | None:
    v = os.environ.get(env_name)
    if v:
        return v.strip()
    p = Path(os.path.expanduser(default_path))
    return p.read_text().strip() if p.is_file() else None


def caption_for(html: str) -> str:
    m = re.search(r"Ribassista|Rialzista|Neutrale", html)
    verdict = m.group(0) if m else "report"
    p = re.search(r"1,\s?\d{4}", html)
    price = p.group(0).replace(" ", "") if p else ""
    today = dt.date.today().strftime("%d/%m/%Y")
    return (f"📊 Report previsionale EUR/USD — {today}\n"
            f"Verdetto: {verdict}" + (f" · prezzo {price}" if price else "")
            + "\nHTML autocontenuto: aprire in browser (grafici e font incorporati).")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=os.path.expanduser("~/eur-usd-brief.html"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    path = Path(os.path.expanduser(args.file))
    if not path.is_file() or path.stat().st_size < 1000:
        print(f"report mancante o troppo piccolo: {path}", file=sys.stderr)
        return 1
    html = path.read_text(encoding="utf-8")
    cap = caption_for(html)
    if args.dry_run:
        print(f"dry-run: invierei {path} ({path.stat().st_size // 1024} KB)\n{cap}")
        return 0

    session = os.environ.get("FX_TELEGRAM_SESSION", os.path.expanduser(f"{CFG_DIR}/telegram.session"))
    api_id = cred("FX_TG_API_ID", f"{CFG_DIR}/api-id.txt")
    api_hash = cred("FX_TG_API_HASH", f"{CFG_DIR}/api-hash.txt")
    if not (api_id and api_hash and Path(session).is_file()):
        print("credenziali Telegram mancanti: impostare FX_TG_API_ID, "
              "FX_TG_API_HASH e FX_TELEGRAM_SESSION (o i file in ~/.config/fx-report/)",
              file=sys.stderr)
        return 1

    from telethon import TelegramClient

    async def run() -> None:
        async with TelegramClient(session, int(api_id), api_hash) as c:
            await c.send_file("me", path, caption=cap,
                              force_document=True)  # niente compressione: resta un documento

    import asyncio
    asyncio.run(run())
    print(f"inviato a Messaggi salvati: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
