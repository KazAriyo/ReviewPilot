from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx

from .config import ModelConfig
from .models import Usage

PRICE_SNAPSHOT_DATE = "2026-12-04"
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-opus-5-6": (4.00, 20.00),
    "gpt-5-mini": (0.25, 2.00),
    "gemini-3.8-flash": (0.75, 3.75),
}

OPENAI_COMPATIBLE_BASES = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "ollama": "http://localhost:11434/v1",
}
KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}


class ProviderError(RuntimeError):
    pass


class AccountError(ProviderError):
    pass


ACCOUNT_PROBLEMS = ("credit balance", "invalid x-api-key", "authentication_error", "permission_error")


@dataclass
class Completion:
    text: str
    usage: Usage


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> Completion: ...


def _cost(model: str, cfg: ModelConfig, tin: int, tout: int) -> float:
    pin, pout = DEFAULT_PRICES.get(model, (0.0, 0.0))
    if cfg.input_price_per_mtok is not None:
        pin = cfg.input_price_per_mtok
    if cfg.output_price_per_mtok is not None:
        pout = cfg.output_price_per_mtok
    return (tin * pin + tout * pout) / 1_000_000


class _HttpProvider:
    def __init__(self, cfg: ModelConfig, client: httpx.Client | None = None):
        self.cfg = cfg
        self.name = cfg.name
        self.client = client or httpx.Client(timeout=cfg.timeout_s)

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        last: Exception | None = None
        wait = 0.0
        for attempt in range(4):
            if attempt:
                time.sleep(wait)
            wait = 2.0 ** attempt
            try:
                r = self.client.post(url, headers=headers, json=body)
                if r.status_code in (429, 500, 502, 503, 504, 529):
                    last = ProviderError(f"HTTP {r.status_code}")
                    try:
                        wait = min(60.0, float(r.headers.get("retry-after", "")))
                    except ValueError:
                        wait = 5.0 * 2 ** attempt
                    continue
                if r.status_code >= 400:
                    kind = AccountError if r.status_code in (400, 401, 403) and any(
                        p in r.text for p in ACCOUNT_PROBLEMS) else ProviderError
                    raise kind(f"HTTP {r.status_code}: {r.text[:300]}")
                data = r.json()
                if not isinstance(data, dict):
                    raise ProviderError("the model server sent an unexpected answer")
                return data
            except ValueError as e:
                raise ProviderError("the model server did not send JSON") from e
            except httpx.TransportError as e:
                last = e
        hint = (" (is the model server running? For Ollama, start it with `ollama serve`)"
                if isinstance(last, httpx.ConnectError) else "")
        raise ProviderError(f"request failed after retries: {last}{hint}")


class AnthropicProvider(_HttpProvider):
    URL = "https://api.anthropic.com/v1/messages"

    def complete(self, system: str, user: str) -> Completion:
        key = os.environ.get(KEY_ENV["anthropic"])
        if not key:
            raise AccountError("ANTHROPIC_API_KEY is not set")
        body = {
            "model": self.cfg.name,
            "max_tokens": self.cfg.max_output_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        if self.cfg.temperature is not None:
            body["temperature"] = self.cfg.temperature
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        t0 = time.perf_counter()
        data = self._post(self.cfg.base_url or self.URL, headers, body)
        dt = time.perf_counter() - t0
        text = "".join(b.get("text", "") for b in data.get("content") or [] if b.get("type") == "text")
        u = data.get("usage") or {}
        tin, tout = int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
        return Completion(text, Usage(input_tokens=tin, output_tokens=tout, latency_s=dt, calls=1,
                                      cost_usd=_cost(self.cfg.name, self.cfg, tin, tout)))


class OpenAICompatibleProvider(_HttpProvider):
    def complete(self, system: str, user: str) -> Completion:
        provider = self.cfg.provider
        base = self.cfg.base_url or OPENAI_COMPATIBLE_BASES[provider]
        headers = {"content-type": "application/json"}
        if provider != "ollama":
            key = os.environ.get(KEY_ENV[provider])
            if not key:
                raise AccountError(f"{KEY_ENV[provider]} is not set")
            headers["authorization"] = f"Bearer {key}"
        body: dict = {
            "model": self.cfg.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if provider == "openai":
            body["max_completion_tokens"] = self.cfg.max_output_tokens
        else:
            body["max_tokens"] = self.cfg.max_output_tokens
        if self.cfg.temperature is not None:
            body["temperature"] = self.cfg.temperature
        if self.cfg.reasoning_effort:
            body["reasoning_effort"] = self.cfg.reasoning_effort
        t0 = time.perf_counter()
        data = self._post(base.rstrip("/") + "/chat/completions", headers, body)
        dt = time.perf_counter() - t0
        text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        u = data.get("usage") or {}
        tin, tout = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
        cost = 0.0 if provider == "ollama" else _cost(self.cfg.name, self.cfg, tin, tout)
        return Completion(text, Usage(input_tokens=tin, output_tokens=tout, latency_s=dt, calls=1, cost_usd=cost))


class MockProvider:
    def __init__(self, responder: Callable[[str, str], str] | None = None, name: str = "mock"):
        self.responder = responder or (lambda s, u: '{"findings": []}')
        self.name = name

    def complete(self, system: str, user: str) -> Completion:
        text = self.responder(system, user)
        return Completion(text, Usage(input_tokens=len(system + user) // 4, output_tokens=len(text) // 4, calls=1))


_ADDED_LINE = re.compile(r"^\s*(\d+) \+\s*\S", re.M)
_REVIEWED_FILE = re.compile(r'<<<UNTRUSTED PATH [0-9a-f]+>>>\n"([^"\n]+)"')


def demo_review(_system: str, user: str) -> str:
    line = _ADDED_LINE.search(user)
    path = _REVIEWED_FILE.search(user)
    if not line or not path:
        return '{"findings": []}'
    return json.dumps({"findings": [{
        "file": path.group(1), "line_start": int(line.group(1)), "line_end": int(line.group(1)),
        "category": "quality", "severity": "medium", "confidence": 0.9,
        "title": "Demo comment: this is where a real finding would appear",
        "message": "The demo provider makes no model call and always comments on the first added line, so you can "
                   "see the format of a review before adding an API key. Use provider anthropic, openai, gemini "
                   "or ollama for a real review.",
    }]})


class FallbackProvider:
    def __init__(self, primary: Provider, fallback: Provider):
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name
        self.failures: list[str] = []

    def complete(self, system: str, user: str) -> Completion:
        try:
            return self.primary.complete(system, user)
        except ProviderError as e:
            completion = self.fallback.complete(system, user)
            self.failures.append(str(e)[:200])
            return completion


def make_provider(cfg: ModelConfig) -> Provider:
    if cfg.provider == "anthropic":
        return AnthropicProvider(cfg)
    if cfg.provider in OPENAI_COMPATIBLE_BASES:
        return OpenAICompatibleProvider(cfg)
    if cfg.provider == "mock":
        return MockProvider(name=cfg.name)
    if cfg.provider == "demo":
        return MockProvider(demo_review, name="demo")
    raise ProviderError(f"unknown provider: {cfg.provider}")
