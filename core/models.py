from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# В датасете есть визиты, где говорящих больше двух: пришли вдвоём (companion)
# или слышен голос из очереди (bystander). Без них не грузится 21 смена из 30.
Speaker = Literal["manager", "visitor", "companion", "bystander", "unknown"]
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
    # Зашли поговорить не по делу: ничего не оформлялось, и это не провал.
    "no_business",
    # Кусок записи, который консультацией не был: радио в вагончике, разговор
    # сотрудников между собой, звонок менеджера в офис.
    "not_a_visit",
]
RiskLevel = Literal["low", "medium", "high"]

# Типы визита из config/script.yaml. Модель обязана выбрать один, потому что
# от него зависит, какие шаги скрипта вообще применимы: у зашедшего поговорить
# нельзя требовать адрес подключения и номер заявки.
VisitType = Literal[
    "new_connection",
    "referral_incoming",
    "referral_outgoing",
    "complaint_no_show",
    "complaint_works_badly",
    "complaint_no_master",
    "billing_question",
    "equipment_question",
    "moved_in",
    "cancel_threat",
    "service_request",
    "small_talk",
    "not_a_visit",
]

# Эмоциональное состояние посетителя. Руководителю важно не само чувство,
# а разница между входом и выходом: ушёл человек спокойнее или злее, чем пришёл.
MoodLabel = Literal[
    "calm",
    "chatty",
    "anxious",
    "frustrated",
    "angry",
    "satisfied",
    "grateful",
    "resigned",
]
MoodTrend = Literal["improved", "stable", "worsened"]

# Насколько модель уверена в типе визита. Границы между соседними типами
# размыты по-настоящему: вопрос по оборудованию и заявка на техобслуживание
# в живой речи различаются одной фразой. Честнее признать неуверенность,
# чем揃 подогнать ответ.
Confidence = Literal["high", "medium", "low"]


class Turn(BaseModel):
    idx: int = Field(ge=0)
    speaker: Speaker
    text: str = Field(min_length=1)
    t_start: float | None = Field(default=None, ge=0)
    t_end: float | None = Field(default=None, ge=0)


class Visit(BaseModel):
    visit_id: str
    shift_id: str
    manager: str = "Не указан"
    started_at: str | None = None
    # секунды от начала записи смены, если визит пришёл из аудио
    t_start: float | None = Field(default=None, ge=0)
    t_end: float | None = Field(default=None, ge=0)
    speakers: list[str] = Field(default_factory=list)
    turns: list[Turn]


class Shift(BaseModel):
    shift_id: str
    village: str | None = None
    date: str | None = None
    coverage: str | None = None
    manager: str = "Не указан"
    recording: dict | None = None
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


OverreachKind = Literal[
    "upsell_unasked",
    "blame_client",
    "unrealistic_promise",
    "rude_brushoff",
]


class Overreach(BaseModel):
    """То, что менеджер сделал лишнего.

    Чек-лист отвечает на вопрос «чего он не сделал». Но половина провалов —
    наоборот: навязал услугу тому, кто не просил, переложил вину на клиента
    до диагностики, пообещал срок, которого нет в регламенте, или отшил
    посетителя. Без отдельного поля это некуда записать.
    """

    kind: OverreachKind
    why: str = ""
    evidence: list[int] = Field(default_factory=list)


class Mood(BaseModel):
    """Эмоциональный срез визита.

    `at_start` и `at_end` обязаны опираться на конкретные реплики, иначе это
    гадание. `trend` выводится из них и отвечает на единственный вопрос, ради
    которого это считают: стало человеку лучше или хуже от разговора.
    """

    at_start: MoodLabel
    at_end: MoodLabel
    trend: MoodTrend
    why: str = ""
    evidence: list[int] = Field(default_factory=list)


class FactCheck(BaseModel):
    claim: str
    turn_idx: int = Field(ge=0)
    status: Literal["correct", "wrong", "uncertain"]
    catalog_ref: str | None = None
    expected: str | None = None


class VisitAnalysis(BaseModel):
    visit_id: str
    visit_type: VisitType | None = None
    visit_type_confidence: Confidence | None = None
    mood: Mood | None = None
    overreach: Overreach | None = None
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
        # Болтун ушёл довольным, а кусок радио вообще не визит: рисковать нечем.
        if self.outcome.label in {"application", "ticket", "resolved_onsite",
                                  "no_business", "not_a_visit"}:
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
    # Сколько визитов кончилось лучше, так же и хуже, чем начиналось.
    mood_trends: dict[str, int] = Field(default_factory=dict)
    # Визиты, после которых человек ушёл раздражённее, чем пришёл: именно их
    # руководитель открывает первыми.
    worsened_visits: list[str] = Field(default_factory=list)
