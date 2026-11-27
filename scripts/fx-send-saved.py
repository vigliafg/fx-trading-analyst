#!/usr/bin/env python3
"""Invia il report FX autocontenuto ai "Messaggi salvati" di Telegram.

Usa la sessione Telethon di ice-uploader (account pipapri). Da lanciare dopo
build_report.py (+ eventuale revisione Claude), quando l'HTML è definitivo.

    python3 fx-send-saved.py [--file PATH] [--dry-run]

Exit 0 = inviato (o dry-run ok), 1 = fallimento.
"""
import argparse
import datetime as dt
import os
import re
import sys
from pathlib import Path

SESSION = os.path.expanduser("~/.ice-uploader.session")
API_ID = os.path.expanduser("~/tg-api-id.txt")
API_HASH = os.path.expanduser("~/tg-api-hash.txt")
DEFAULT_FILE = os.path.expanduser("~/eur-usd-brief.html")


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
    ap.add_argument("--file", default=DEFAULT_FILE)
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

    from telethon import TelegramClient  # venv ice-uploader

    async def run() -> None:
        api_id = int(Path(API_ID).read_text().strip())
        api_hash = Path(API_HASH).read_text().strip()
        async with TelegramClient(SESSION, api_id, api_hash) as c:
            await c.send_file("me", path, caption=cap,
                              force_document=True)  # niente compressione: resta un documento

    import asyncio
    asyncio.run(run())
    print(f"inviato a Messaggi salvati: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
