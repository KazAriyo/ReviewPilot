"""Team configuration loaded from `.reviewpilot.yml` in the reviewed repository.

Every evaluation condition (C1-C5) is a combination of the switches in `features`,
so an ablation run is a config change, not a code change.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from .models import Severity

_SEVERITY_ORDER = {Severity.LOW: 0, Severity.MEDIUM: 1, Severity.HIGH: 2}


class Features(BaseModel):
    context: bool = True  # C2: repository context retrieval
    semgrep: bool = True  # C3: Semgrep findings passed to the model
    verify: bool = False  # C4: second-pass verification filter
    agent: bool = False  # C5: bounded tool loop


class ModelConfig(BaseModel):
    provider: str = "anthropic"  # anthropic | openai | gemini | ollama | mock
    name: str = "claude-haiku-5-5"
    base_url: str | None = None
    temperature: float = 0.0
    max_output_tokens: int = 2000
    # USD per million tokens; used for cost accounting only.
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None
    timeout_s: float = 90.0


class Config(BaseModel):
    model: ModelConfig = Field(default_factory=ModelConfig)
    features: Features = Field(default_factory=Features)
    ignore_paths: list[str] = Field(default_factory=lambda: ["**/migrations/**", "**/*.lock"])
    include_extensions: list[str] = Field(default_factory=lambda: [".py"])
    min_severity: Severity = Severity.LOW
    min_confidence: float = 0.3
    max_comments: int = 25
    max_unit_tokens: int = 6000
    context_tokens: int = 2500
    agent_max_steps: int = 5
    semgrep_config: str | None = None  # default: bundled rules
    custom_rules: list[str] = Field(default_factory=list)  # plain-language team rules

    def wants_file(self, path: str) -> bool:
        if self.include_extensions and not any(path.endswith(e) for e in self.include_extensions):
            return False
        return not any(fnmatch.fnmatch(path, pat) for pat in self.ignore_paths)

    def passes_threshold(self, severity: Severity, confidence: float) -> bool:
        return (
            _SEVERITY_ORDER[severity] >= _SEVERITY_ORDER[self.min_severity]
            and confidence >= self.min_confidence
        )


CONDITIONS: dict[str, Features] = {
    "C1": Features(context=False, semgrep=False, verify=False, agent=False),
    "C2": Features(context=True, semgrep=False, verify=False, agent=False),
    "C3": Features(context=True, semgrep=True, verify=False, agent=False),
    "C4": Features(context=True, semgrep=True, verify=True, agent=False),
    "C5": Features(context=True, semgrep=True, verify=False, agent=True),
}


def load_config(path: str | Path | None) -> Config:
    if path is None:
        return Config()
    p = Path(path)
    if not p.exists():
        return Config()
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return Config.model_validate(data)
