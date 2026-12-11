from __future__ import annotations

import fnmatch
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .models import Severity


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Features(Strict):
    context: bool = True
    semgrep: bool = True
    verify: bool = False
    agent: bool = False
    witness: bool = False
    deliberate: bool = False
    think: str | None = None
    rich_context: bool = False
    deep_context: bool = False
    related_tests: bool = False
    history: bool = False
    escalate: bool = False
    pr_pass: bool = False


class ModelConfig(Strict):
    provider: str = "anthropic"
    name: str = "claude-haiku-5-5"
    base_url: str | None = None
    temperature: float | None = None
    max_output_tokens: int = 2000
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None
    timeout_s: float = 90.0
    reasoning_effort: str | None = None


class Escalation(Strict):
    model: ModelConfig | None = None
    on_security: bool = False
    on_doubt: bool = True
    silent_min_lines: int = Field(default=4, ge=0)
    mode: Literal["replace", "union"] = "union"


class Config(Strict):
    model: ModelConfig = Field(default_factory=ModelConfig)
    escalation: Escalation = Field(default_factory=Escalation)
    fallback: ModelConfig | None = None
    features: Features = Field(default_factory=Features)
    ignore_paths: list[str] = Field(default_factory=lambda: ["migrations/**", "**/migrations/**", "*.lock",
                                                             "**/*.lock"])
    include_extensions: list[str] = Field(default_factory=lambda: [".py"])
    min_severity: Severity = Severity.LOW
    inline_min_severity: Severity = Severity.MEDIUM
    inline_min_confidence: float = 0.6
    samples: int = Field(default=1, ge=1, le=5)
    suggest_changes: bool = False
    incremental: bool = True
    conversation: bool = True
    learn_from_feedback: bool = True
    inline_min_support: float = 0.5
    min_confidence: float = 0.3
    max_comments: int = 25
    max_unit_tokens: int = 6000
    context_tokens: int = 2500
    tests_tokens: int = 1200
    pr_tokens: int = 8000
    agent_max_steps: int = 5
    witness_python: str | None = None
    witness_user: str | None = None
    witness_same_user: bool = False
    witness_timeout: int = 60
    semgrep_config: str | None = None
    custom_rules: list[str] = Field(default_factory=list)

    def wants_file(self, path: str) -> bool:
        if self.include_extensions and not any(path.endswith(e) for e in self.include_extensions):
            return False
        return not any(fnmatch.fnmatch(path, pat) for pat in self.ignore_paths)

    def passes_threshold(self, severity: Severity, confidence: float) -> bool:
        return severity.rank >= self.min_severity.rank and confidence >= self.min_confidence


CONDITIONS: dict[str, Features] = {
    "C1": Features(context=False, semgrep=False, verify=False, agent=False),
    "C2": Features(context=True, semgrep=False, verify=False, agent=False),
    "C3": Features(context=True, semgrep=True, verify=False, agent=False),
    "C4": Features(context=True, semgrep=True, verify=True, agent=False),
    "C5": Features(context=True, semgrep=True, verify=False, agent=True),
    "C6": Features(context=True, semgrep=True, verify=False, agent=False, witness=True),
    "C7a": Features(context=True, semgrep=True, verify=False, agent=False, think="medium"),
    "C7b": Features(context=True, semgrep=True, verify=False, agent=False, deliberate=True),
    "C7c": Features(context=True, semgrep=True, verify=False, agent=False, rich_context=True),
    "C7": Features(context=True, semgrep=True, verify=False, agent=False, deliberate=True, think="medium",
                   rich_context=True),
    "C8": Features(context=True, semgrep=True, verify=False, agent=False, deliberate=True, think="medium",
                   rich_context=True, deep_context=True, related_tests=True, history=True),
    "C3e": Features(context=True, semgrep=True, verify=False, agent=False, escalate=True),
}
ESCALATION_MODEL = ModelConfig(name="claude-sonnet-5-5")


def tune_model(model: ModelConfig, features: Features) -> ModelConfig:
    model = model.model_copy()
    if features.think and not model.reasoning_effort:
        model.reasoning_effort = features.think
    if model.reasoning_effort and model.provider == "anthropic":
        model.max_output_tokens = max(model.max_output_tokens, 16000)
        model.timeout_s = max(model.timeout_s, 240.0)
    elif features.deliberate:
        model.max_output_tokens = max(model.max_output_tokens, 6000)
    return model


def parse_config(text: str | None) -> Config:
    return Config.model_validate(yaml.safe_load(text or "") or {})


def load_config(path: str | Path | None) -> Config:
    if path is None or not Path(path).exists():
        return Config()
    return parse_config(Path(path).read_text(encoding="utf-8"))
