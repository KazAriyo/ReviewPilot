"""Provider-agnostic LLM interface.

Every provider exposes `complete(system, user) -> Completion`. Cloud providers are called
over plain HTTPS with httpx (no vendor SDKs), so adding one is a few lines.
API keys are read from environment variables only; they are never logged.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx

from .config import ModelConfig
from .models import Usage

# USD per million tokens (input, output). Snapshot taken 4 December 2026 from published
# price lists; override in .reviewpilot.yml. Report the snapshot date with any cost result.
PRICE_SNAPSHOT_DATE = "2026-12-04"
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "gpt-5-mini": (0.25, 2.00),
    "gpt-5.4-mini": (0.75, 4.50),
    "gemini-3.8-flash": (0.75, 3.75),  # doubles to 1.50/7.50 from 1 January 2027
    "gemini-3.1-flash-lite": (0.25, 1.50),
}

OPENAI_COMPATIBLE_BASES = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "ollama": "http://localhost:11434/v1",
}
KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}


class ProviderError(RuntimeError):
    pass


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
        for attempt in range(3):
            try:
                r = self.client.post(url, headers=headers, json=body)
                if r.status_code in (429, 500, 502, 503, 504, 529):
                    last = ProviderError(f"HTTP {r.status_code}")
                    time.sleep(2 ** attempt)
                    continue
                if r.status_code >= 400:
                    # Never include headers (they hold the key) in errors.
                    raise ProviderError(f"HTTP {r.status_code}: {r.text[:300]}")
                return r.json()
            except httpx.TransportError as e:
                last = e
                time.sleep(2 ** attempt)
        raise ProviderError(f"request failed after retries: {last}")


class AnthropicProvider(_HttpProvider):
    URL = "https://api.anthropic.com/v1/messages"

    def complete(self, system: str, user: str) -> Completion:
        key = os.environ.get(KEY_ENV["anthropic"])
        if not key:
            raise ProviderError("ANTHROPIC_API_KEY is not set")
        body = {
            "model": self.cfg.name,
            "max_tokens": self.cfg.max_output_tokens,
            "temperature": self.cfg.temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        t0 = time.perf_counter()
        data = self._post(self.cfg.base_url or self.URL, headers, body)
        dt = time.perf_counter() - t0
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        u = data.get("usage", {})
        tin, tout = int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
        return Completion(text, Usage(input_tokens=tin, output_tokens=tout, latency_s=dt, calls=1,
                                      cost_usd=_cost(self.cfg.name, self.cfg, tin, tout)))


class OpenAICompatibleProvider(_HttpProvider):
    """OpenAI, Google Gemini (OpenAI-compatible endpoint) and local Ollama."""

    def complete(self, system: str, user: str) -> Completion:
        provider = self.cfg.provider
        base = self.cfg.base_url or OPENAI_COMPATIBLE_BASES[provider]
        headers = {"content-type": "application/json"}
        if provider != "ollama":
            key = os.environ.get(KEY_ENV[provider])
            if not key:
                raise ProviderError(f"{KEY_ENV[provider]} is not set")
            headers["authorization"] = f"Bearer {key}"
        body: dict = {
            "model": self.cfg.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        if provider == "openai":
            body["max_completion_tokens"] = self.cfg.max_output_tokens
        else:
            body["max_tokens"] = self.cfg.max_output_tokens
            body["temperature"] = self.cfg.temperature
        t0 = time.perf_counter()
        data = self._post(base.rstrip("/") + "/chat/completions", headers, body)
        dt = time.perf_counter() - t0
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        u = data.get("usage") or {}
        tin, tout = int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
        cost = 0.0 if provider == "ollama" else _cost(self.cfg.name, self.cfg, tin, tout)
        return Completion(text, Usage(input_tokens=tin, output_tokens=tout, latency_s=dt, calls=1, cost_usd=cost))


class MockProvider:
    """Deterministic provider for tests and offline demos.

    `responder(system, user) -> str` returns the raw model text.
    """

    def __init__(self, responder: Callable[[str, str], str] | None = None, name: str = "mock"):
        self.responder = responder or (lambda s, u: '{"findings": []}')
        self.name = name
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str) -> Completion:
        self.calls.append((system, user))
        text = self.responder(system, user)
        return Completion(text, Usage(input_tokens=len(system + user) // 4, output_tokens=len(text) // 4, calls=1))


def make_provider(cfg: ModelConfig) -> Provider:
    if cfg.provider == "anthropic":
        return AnthropicProvider(cfg)
    if cfg.provider in OPENAI_COMPATIBLE_BASES:
        return OpenAICompatibleProvider(cfg)
    if cfg.provider == "mock":
        return MockProvider(name=cfg.name)
    raise ProviderError(f"unknown provider: {cfg.provider}")
