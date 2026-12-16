"""chat() with the same LLMResponse shape as promo/llm.py: the kit's Anthropic wrapper when ANTHROPIC_API_KEY
is set, then OpenAI, then Groq, then the kit's mock.

Keys come from the environment or llm.env (OPEN_AI_API_KEY, Groq_API_KEY). promo/llm.py is left untouched.
Text-only: the planner asks for JSON in the prompt and validates it itself, so no tools are passed.
"""
from __future__ import annotations

import logging
import os
from functools import partial

from dotenv import load_dotenv

from . import llm as kit_llm
from .constants import (FORCE_MOCK_VAR, GROQ_BASE_URL, GROQ_KEY_VAR, GROQ_MODEL, LLM_ENV_PATHS,
                        LLM_MAX_TOKENS, LLM_SDK_RETRIES, LLM_TIMEOUT_S, OPENAI_KEY_VAR, OPENAI_MODEL)
from .llm import LLMResponse

log = logging.getLogger(__name__)
_dead: set[str] = set()   # providers that cannot work this run (no credit, bad key, unknown model): skip them
for _p in LLM_ENV_PATHS:
    if _p.exists():
        load_dotenv(_p, override=False)


def _providers() -> list[tuple[str, object]]:
    """(name, call(system, messages)) for every provider with a key, in preference order."""
    if os.environ.get(FORCE_MOCK_VAR) == "1":
        return []
    out = []
    if os.environ.get("ANTHROPIC_API_KEY"):   # the kit's own wrapper, as the brief's setup expects
        out.append(("anthropic", lambda s, m: kit_llm._real_chat(s, m, None, LLM_MAX_TOKENS)))
    for name, key, base_url, model in (("openai", os.environ.get(OPENAI_KEY_VAR), None, OPENAI_MODEL),
                                       ("groq", os.environ.get(GROQ_KEY_VAR), GROQ_BASE_URL, GROQ_MODEL)):
        if key:
            out.append((name, partial(_openai_chat, key, base_url, model)))
    return [p for p in out if p[0] not in _dead]


def _is_permanent(e: Exception) -> bool:
    """No credit, bad key, unknown model or missing SDK will not fix itself by retrying (either SDK)."""
    if isinstance(e, ImportError) or type(e).__name__ in ("AuthenticationError", "NotFoundError", "PermissionDeniedError"):
        return True
    return "insufficient_quota" in str(e) or "credit balance" in str(e)


def _openai_chat(key: str, base_url: str | None, model: str, system: str, messages: list) -> LLMResponse:
    from openai import OpenAI
    client = OpenAI(api_key=key, base_url=base_url, timeout=LLM_TIMEOUT_S, max_retries=LLM_SDK_RETRIES)
    r = client.chat.completions.create(
        model=model, max_tokens=LLM_MAX_TOKENS, response_format={"type": "json_object"},
        messages=[{"role": "system", "content": system}, *messages])
    text = r.choices[0].message.content or ""
    return LLMResponse(text=text, tool_calls=[], stop_reason=r.choices[0].finish_reason or "",
                       raw_content=[{"type": "text", "text": text}])


def chat(system: str, messages: list) -> tuple[LLMResponse, str]:
    """Returns (response, provider name). Falls through providers on any API error; never raises."""
    for name, call in _providers():
        try:
            return call(system, messages), name
        except Exception as e:  # network, auth, bad model name: try the next provider
            if _is_permanent(e):
                _dead.add(name)
            log.warning("%s call failed (%s%s); trying next provider", name, type(e).__name__,
                        ", skipping it for this run" if name in _dead else "")
    return kit_llm._mock.chat(system, messages, None, LLM_MAX_TOKENS), "mock"
