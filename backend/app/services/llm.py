"""LLM provider abstraction.

`anthropic` calls the Claude Messages API. It is only used when an API key is configured AND
ALLOW_EXTERNAL_AI_PROCESSING is enabled; student identifiers are pseudonymised before any request.
Otherwise the application uses its deterministic, clearly-labelled demo synthesiser.
"""

import json
import re
from dataclasses import dataclass

import httpx

from app.config import get_settings


class LLMError(RuntimeError):
    pass


@dataclass
class ProviderInfo:
    name: str
    model: str | None
    external: bool
    reason: str


def active_provider() -> ProviderInfo:
    s = get_settings()
    if s.llm_provider == "anthropic":
        if not s.anthropic_api_key:
            return ProviderInfo("demo", None, False, "LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set.")
        if not s.allow_external_ai_processing:
            return ProviderInfo("demo", None, False,
                                "External AI processing is disabled (ALLOW_EXTERNAL_AI_PROCESSING=false).")
        return ProviderInfo("anthropic", s.anthropic_model, True, "Claude API configured.")
    return ProviderInfo("demo", None, False, "Demo provider selected (no external AI service is used).")


class AnthropicClient:
    def __init__(self):
        s = get_settings()
        self.api_key, self.model, self.base, self.timeout = (s.anthropic_api_key, s.anthropic_model,
                                                             s.anthropic_base_url, s.llm_timeout_seconds)

    def complete(self, system: str, messages: list[dict], max_tokens: int = 4000) -> str:
        try:
            resp = httpx.post(
                f"{self.base}/v1/messages",
                headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": self.model, "max_tokens": max_tokens, "temperature": 0.1, "system": system,
                      "messages": messages},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Claude API request failed ({type(exc).__name__}).") from exc
        data = resp.json()
        return "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")


def extract_json(text: str) -> dict:
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, ValueError) as exc:
        raise LLMError("The model response was not valid JSON.") from exc


class Pseudonymiser:
    """Replaces student identifiers with stable placeholders before text leaves the system."""

    def __init__(self, name: str | None, student_number: str | None, email: str | None):
        self.pairs: list[tuple[str, str]] = []
        if email:
            self.pairs.append((email, "[STUDENT_EMAIL]"))
        if student_number:
            self.pairs.append((student_number, "[STUDENT_ID]"))
        if name:
            self.pairs.append((name, "[STUDENT]"))
            for part in sorted(name.split(), key=len, reverse=True):
                if len(part) > 2:
                    self.pairs.append((part, "[STUDENT]"))

    def apply(self, text: str) -> str:
        for real, token in self.pairs:
            text = re.sub(re.escape(real), token, text, flags=re.I)
        return text

    def apply_obj(self, obj):
        if isinstance(obj, str):
            return self.apply(obj)
        if isinstance(obj, list):
            return [self.apply_obj(v) for v in obj]
        if isinstance(obj, dict):
            return {k: self.apply_obj(v) for k, v in obj.items()}
        return obj
