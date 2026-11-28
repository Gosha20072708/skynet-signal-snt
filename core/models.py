from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


Speaker = Literal["manager", "visitor", "unknown"]
ChecklistStatus = Literal[
    "done", "partial", "missed", "not_applicable", "unknown"
]
OutcomeLabel = Literal[
    "application",
    "ticket",
    "resolved_onsite",
    "promised_callback",
    "thinking",
    "rejected",
    "churn_risk",
]
RiskLevel = Literal["low", "medium", "high"]


class Turn(BaseModel):
    idx: int = Field(ge=0)
    speaker: Speaker
    text: str = Field(min_length=1)
    t_start: float | None = Field(default=None, ge=0)


class Visit(BaseModel):
    visit_id: str
    shift_id: str
    manager: str = "Не указан"
    started_at: str | None = None
    turns: list[Turn]


class Shift(BaseModel):
    shift_id: str
    village: str | None = None
    date: str | None = None
    coverage: str | None = None
    manager: str = "Не указан"
    visits: list[Visit]


class Outcome(BaseModel):
    label: OutcomeLabel
    evidence: list[int] = Field(default_factory=list)


class ChecklistItem(BaseModel):
    step_id: str
    status: ChecklistStatus
    evidence: list[int] = Field(default_factory=list)
    comment: str = ""


class RefusalReason(BaseModel):
    code: str
    evidence: list[int] = Field(default_factory=list)


class BreakPoint(BaseModel):
    turn_idx: int = Field(ge=0)
    why: str


class GoodMove(BaseModel):
    comment: str
    evidence: list[int] = Field(default_factory=list)


class FactCheck(BaseModel):
    claim: str
    turn_idx: int = Field(ge=0)
    status: Literal["correct", "wrong", "uncertain"]
    catalog_ref: str | None = None
    expected: str | None = None


class VisitAnalysis(BaseModel):
    visit_id: str
    outcome: Outcome
    checklist: list[ChecklistItem] = Field(default_factory=list)
    refusal_reasons: list[RefusalReason] = Field(default_factory=list)
    break_point: BreakPoint | None = None
    good_moves: list[GoodMove] = Field(default_factory=list)
    facts: list[FactCheck] = Field(default_factory=list)
    insufficient: list[str] = Field(default_factory=list)

    @property
    def completion_percent(self) -> int:
        applicable = [
            item
            for item in self.checklist
            if item.status not in {"not_applicable", "unknown"}
        ]
        if not applicable:
            return 0
        score = sum(
            1 if item.status == "done" else 0.5 if item.status == "partial" else 0
            for item in applicable
        )
        return round(100 * score / len(applicable))

    @property
    def risk_level(self) -> RiskLevel:
        if self.outcome.label in {"application", "ticket", "resolved_onsite"}:
            return "low"
        if self.outcome.label == "promised_callback":
            return "medium"
        return "high"


class StepGap(BaseModel):
    step_id: str
    count: int
    visit_ids: list[str]


class ReasonStat(BaseModel):
    code: str
    count: int
    visit_ids: list[str]


class PlanItem(BaseModel):
    priority: int
    pattern: str
    business_impact: str
    action: str
    target_metric: str
    visit_ids: list[str]


class ShiftSummary(BaseModel):
    shift_id: str
    total_visits: int
    outcome_counts: dict[str, int]
    conversion_percent: int
    average_script_completion: int
    step_gaps: list[StepGap]
    manager_gap_matrix: dict[str, dict[str, int]] = Field(default_factory=dict)
    top_refusal_reasons: list[ReasonStat]
    good_moves: list[GoodMove]
    next_shift_plan: list[PlanItem]
