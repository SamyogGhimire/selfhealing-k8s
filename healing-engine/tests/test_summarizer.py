import asyncio

import httpx

from app import summarizer

INCIDENT = {
    "target": "gateway",
    "fault_injected": "cpu_spike",
    "diagnosis": "cpu_spike",
    "diagnosis_confidence": 0.85,
    "attempts": [{"action": "scale_out", "outcome": "success", "time_to_recover_s": 24.0}],
    "success": True,
    "mttr_s": 80.0,
}


def run(coro):
    return asyncio.run(coro)


def test_template_summary_names_actions_and_outcome():
    text = summarizer.template_summary(INCIDENT)
    assert "scale_out" in text and "Recovered" in text


def test_falls_back_to_template_when_ollama_is_down(monkeypatch):
    monkeypatch.setattr(summarizer, "OLLAMA_URL", "http://127.0.0.1:1")
    text, source = run(summarizer.summarize(INCIDENT))
    assert source == "template" and "gateway" in text


def test_rejects_garbage_model_output(monkeypatch):
    async def fake_post(self, url, **kwargs):
        return httpx.Response(200, json={"response": "ok"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    text, source = run(summarizer.summarize(INCIDENT))
    assert source == "template"


def test_accepts_reasonable_model_output(monkeypatch):
    good = "The gateway CPU saturated. Scaling out split the load. The incident recovered in 80 seconds."

    async def fake_post(self, url, **kwargs):
        return httpx.Response(200, json={"response": good}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    text, source = run(summarizer.summarize(INCIDENT))
    assert source == "llm" and text == good


def test_strips_model_preamble():
    raw = "Here's a 3-sentence explanation of the incident:\n\nThe gateway CPU saturated and scaling out fixed it."
    assert summarizer._clean(raw) == "The gateway CPU saturated and scaling out fixed it."
