from __future__ import annotations

import fnmatch
from pathlib import Path
import yaml
from pydantic import BaseModel, ConfigDict, Field

from .models import Severity


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Features(Strict):
    context: bool = True
    semgrep: bool = True
    escalate: bool = False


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


class Config(Strict):
    model: ModelConfig = Field(default_factory=ModelConfig)
    escalation_model: ModelConfig = Field(default_factory=lambda: ModelConfig(name="claude-sonnet-5-5"))
    fallback: ModelConfig | None = None
    features: Features = Field(default_factory=Features)
    ignore_paths: list[str] = Field(default_factory=lambda: ["migrations/**", "**/migrations/**", "*.lock",
                                                             "**/*.lock"])
    include_extensions: list[str] = Field(default_factory=lambda: [".py"])
    min_severity: Severity = Severity.LOW
    inline_min_severity: Severity = Severity.MEDIUM
    inline_min_confidence: float = 0.6
    suggest_changes: bool = False
    incremental: bool = True
    min_confidence: float = 0.3
    max_comments: int = 25
    max_unit_tokens: int = 6000
    context_tokens: int = 2500
    semgrep_config: str | None = None
    custom_rules: list[str] = Field(default_factory=list)

    def wants_file(self, path: str) -> bool:
        if self.include_extensions and not any(path.endswith(e) for e in self.include_extensions):
            return False
        return not any(fnmatch.fnmatch(path, pat) for pat in self.ignore_paths)

    def passes_threshold(self, severity: Severity, confidence: float) -> bool:
        return severity.rank >= self.min_severity.rank and confidence >= self.min_confidence


CONDITIONS: dict[str, Features] = {
    "C1": Features(context=False, semgrep=False),
    "C2": Features(context=True, semgrep=False),
    "C3": Features(context=True, semgrep=True),
    "C3e": Features(context=True, semgrep=True, escalate=True),
}


def parse_config(text: str | None) -> Config:
    return Config.model_validate(yaml.safe_load(text or "") or {})


def load_config(path: str | Path | None) -> Config:
    if path is None or not Path(path).exists():
        return Config()
    return parse_config(Path(path).read_text(encoding="utf-8"))
