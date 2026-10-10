import os

import httpx

from .log import log

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")


async def notify(text: str) -> str:
    """Send to every configured channel. Returns the channel(s) used, or 'log' if none."""
    sent = []
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            if DISCORD_WEBHOOK_URL:
                await client.post(DISCORD_WEBHOOK_URL, json={"content": text[:1900]})
                sent.append("discord")
            if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
                await client.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                    json={"chat_id": TELEGRAM_CHAT_ID, "text": text[:3900]},
                )
                sent.append("telegram")
    except Exception as exc:
        log("notify_failed", error=type(exc).__name__)
    if not sent:
        log("notification", channel="log", text=text)
        return "log"
    return ",".join(sent)
