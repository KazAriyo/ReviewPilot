"""Core data model shared by the pipeline, the baseline and the evaluation harness.

A Finding is the single unit everything revolves around: the LLM produces findings,
Semgrep/Pylint produce findings, and the scorer matches findings to ground truth.
"""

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


class Source(str, Enum):
    LLM = "llm"
    SEMGREP = "semgrep"
    PYLINT = "pylint"


class Finding(BaseModel):
    """One issue reported on a line range of a file (new-side line numbers)."""

    file: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    category: Category
    severity: Severity = Severity.MEDIUM
    title: str = Field(max_length=200)
    message: str = Field(max_length=2000)
    suggestion: str | None = Field(default=None, max_length=2000)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    cwe: str | None = None
    source: Source = Source.LLM
    rule_id: str | None = None

    @field_validator("line_end")
    @classmethod
    def _end_after_start(cls, v: int, info) -> int:
        start = info.data.get("line_start")
        if start is not None and v < start:
            return start
        return v

    def overlaps(self, start: int, end: int, tolerance: int = 0) -> bool:
        return self.line_start - tolerance <= end and start <= self.line_end + tolerance


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_s: float = 0.0
    calls: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cost_usd += other.cost_usd
        self.latency_s += other.latency_s
        self.calls += other.calls


class ReviewResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    dropped: list[dict] = Field(default_factory=list)  # rejected model output, with reason
    usage: Usage = Field(default_factory=Usage)
    wall_time_s: float = 0.0
    model: str = ""
    condition: str = ""
    units_reviewed: int = 0
