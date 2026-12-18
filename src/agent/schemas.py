"""Typed data that the model, the tools and the evaluation share."""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from src.config import ROOT

# component name -> short description, shown to the model
COMPONENTS: dict[str, str] = json.loads(
    (ROOT / "data" / "components.json").read_text(encoding="utf-8")
)

Category = Literal["crash", "wrong_behavior", "platform", "not_a_bug"]
Severity = Literal["critical", "high", "medium", "low"]
Component = Literal[tuple(COMPONENTS)]  # type: ignore[valid-type]
Confidence = Literal["high", "medium", "low"]


class Classification(BaseModel):
    category: Category
    severity: Severity
    component: Component
    symbols: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)


class Diagnosis(BaseModel):
    target_file: str
    reason: str
    confidence: Confidence


class IssueReport(BaseModel):
    """The final, structured report."""

    issue_id: str
    title: str
    category: Category
    severity: Severity
    component: Component
    target_file: str | None
    reason: str
    confidence: Confidence
    evidence: list[str] = Field(default_factory=list)
