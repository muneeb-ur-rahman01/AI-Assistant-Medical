"""OpenAI-compatible chat client for a privately hosted Qwen/Llama model served by vLLM (PRD §7).

All LLM output is schema-constrained (JSON schema guided decoding) and validated by the caller.
When no endpoint is configured the system uses deterministic fallbacks — it never guesses.
"""
from __future__ import annotations

import json
import logging

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)
PROMPT_VERSION = "2026.12.0"


class LLMUnavailable(RuntimeError):
    pass


def enabled() -> bool:
    s = get_settings()
    return bool(s.llm_base_url and s.llm_model)


def model_version() -> str:
    s = get_settings()
    return f"{s.llm_model}" if enabled() else "none(deterministic)"


def chat_json(system: str, user: str, schema: dict, temperature: float = 0.0, timeout: float = 30.0) -> dict:
    """Call the model with guided JSON decoding and return the parsed object."""
    if not enabled():
        raise LLMUnavailable("LLM endpoint not configured")
    s = get_settings()
    headers = {"Authorization": f"Bearer {s.llm_api_key}"} if s.llm_api_key else {}
    body = {
        "model": s.llm_model,
        "temperature": temperature,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "out", "schema": schema, "strict": True}},
    }
    try:
        resp = httpx.post(f"{s.llm_base_url.rstrip('/')}/chat/completions", json=body, headers=headers, timeout=timeout)
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        return json.loads(content)
    except (httpx.HTTPError, KeyError, json.JSONDecodeError) as exc:
        log.warning("LLM call failed: %s", exc)
        raise LLMUnavailable(str(exc)) from exc
