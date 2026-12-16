"""Envío de mensajes a Telegram (bot del panel). El token y el Id van en los secretos de GitHub."""
from __future__ import annotations

import html
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

PANEL_URL = "https://10kike.github.io/panel-inversion/"
LIMIT = 3900  # Telegram admite 4096 caracteres por mensaje


def esc(s) -> str:
    return html.escape(str(s), quote=False)


def configured() -> bool:
    return bool(os.environ.get("TELEGRAM_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_ID", "").strip())


def _post(text: str) -> bool:
    tok = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request("https://api.telegram.org/bot" + tok + "/sendMessage", data=data)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return bool(json.load(r).get("ok"))
        except urllib.error.HTTPError as e:
            try:
                desc = json.load(e).get("description", "")
            except Exception:  # noqa: BLE001
                desc = ""
            print("  Telegram rechazó el mensaje:", e.code, desc)
            if e.code == 429:
                time.sleep(5)
                continue
            return False
        except Exception as e:  # noqa: BLE001
            print("  Telegram no responde:", type(e).__name__)
            time.sleep(3)
    return False


def send(text: str) -> bool:
    """Envía el texto (HTML de Telegram); si es largo, lo parte por líneas. Sin secretos, solo lo imprime."""
    text = text.strip()
    if not text:
        return True
    if not configured():
        print("[Telegram sin configurar] Mensaje que se habría enviado:")
        print(text)
        return False
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > LIMIT and cur:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur)
    ok = True
    for p in parts:
        ok = _post(p) and ok
        time.sleep(0.5)
    return ok
