from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Category(str, Enum):
    LOGIC = "logic"
    SECURITY = "security"
    QUALITY = "quality"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        return ("low", "medium", "high").index(self.value)


class Source(str, Enum):
    LLM = "llm"
    SEMGREP = "semgrep"
    PYLINT = "pylint"


class WitnessOutcome(str, Enum):
    WITNESSED = "witnessed"
    REFUTED = "refuted"
    BROKEN = "broken"
    TIMEOUT = "timeout"


class Finding(BaseModel):
    file: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    category: Category
    severity: Severity = Severity.MEDIUM
    title: str = Field(max_length=200)
    message: str = Field(max_length=2000)
    suggestion: str | None = Field(default=None, max_length=2000)
    replacement: str | None = Field(default=None, max_length=4000)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    cwe: str | None = None
    source: Source = Source.LLM
    rule_id: str | None = None
    witness: WitnessOutcome | None = None
    witness_test: str | None = Field(default=None, max_length=8000)
    votes: int | None = Field(default=None, ge=1)
    support: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("line_end")
    @classmethod
    def _end_after_start(cls, v: int, info) -> int:
        return max(v, info.data.get("line_start") or v)

    def overlaps(self, start: int, end: int, tolerance: int = 0) -> bool:
        return self.line_start - tolerance <= end and start <= self.line_end + tolerance


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    calls: int = 0
    thinking_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.thinking_tokens += other.thinking_tokens
        self.cost_usd += other.cost_usd
        self.latency_s += other.latency_s
        self.calls += other.calls


class ReviewResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    dropped: list[dict] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    wall_time_s: float = 0.0
    model: str = ""
    condition: str = ""
    units_reviewed: int = 0
    units_escalated: int = 0
    walkthrough: list[str] = Field(default_factory=list)
    impacts: list[Finding] = Field(default_factory=list)
    tool_calls: int = 0
    errors: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
