import os
import re

import httpx

from .log import log

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")
SUMMARY_TIMEOUT_S = float(os.environ.get("OLLAMA_TIMEOUT_S", "25"))


def _clean(text: str) -> str:
    text = re.sub(r"^\s*here(?:'s| is)[^\n]*:\s*", "", text.strip(), flags=re.IGNORECASE)
    return text.strip().strip('"').strip()


def _facts(inc: dict) -> str:
    attempts = inc.get("attempts") or []
    lines = [
        f"target service: {inc.get('target')}",
        f"injected fault (ground truth, may be unknown): {inc.get('fault_injected') or 'unknown'}",
        f"diagnosed as: {inc.get('diagnosis') or 'not diagnosed'}",
        f"diagnosis confidence: {inc.get('diagnosis_confidence')}",
    ]
    for i, a in enumerate(attempts, 1):
        lines.append(
            f"attempt {i}: action={a.get('action')} outcome={a.get('outcome')} "
            f"time_to_recover_s={a.get('time_to_recover_s')}"
        )
    lines.append(f"resolved: {inc.get('success')} mttr_s: {inc.get('mttr_s')}")
    return "\n".join(lines)


def template_summary(inc: dict) -> str:
    attempts = inc.get("attempts") or []
    if not attempts:
        return (
            f"{inc.get('target')} showed an anomaly diagnosed as {inc.get('diagnosis') or 'unknown'}. "
            "No action was taken yet. Next step: review the metrics on the dashboard."
        )
    tried = " -> ".join(f"{a['action']} ({a['outcome']})" for a in attempts)
    if inc.get("success"):
        outcome = f"Recovered after {len(attempts)} attempt(s) in {inc.get('mttr_s'):.0f}s."
    else:
        outcome = "Not recovered within the attempt budget; escalate to a human."
    return (
        f"{inc.get('target')} showed a {inc.get('diagnosis') or 'unknown'} anomaly. "
        f"Actions tried: {tried}. {outcome}"
    )


async def summarize(inc: dict) -> tuple[str, str]:
    prompt = (
        "You explain a server incident to an engineer in 3 short sentences: what happened, "
        "the likely cause, and what the system did and the outcome. Use only the facts below. "
        "Do not invent details and do not suggest commands.\n\n" + _facts(inc)
    )
    try:
        async with httpx.AsyncClient(timeout=SUMMARY_TIMEOUT_S) as client:
            resp = await client.post(
                f"{OLLAMA_URL}/api/generate",
                json={
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"num_predict": 160, "temperature": 0.2},
                },
            )
            resp.raise_for_status()
            text = _clean(resp.json().get("response") or "")
        if 40 <= len(text) <= 1200:
            return text, "llm"
        log("summary_rejected", reason="empty_or_garbage", length=len(text))
    except Exception as exc:
        log("summary_fallback", reason=type(exc).__name__)
    return template_summary(inc), "template"
