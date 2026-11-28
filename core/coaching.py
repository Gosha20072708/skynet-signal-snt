"""Descriptive before/after monitoring; no causal or sales-lift inference."""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from core.models import Shift, VisitAnalysis

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class CoachingSession:
    session_id: str
    title: str
    step_id: str
    instruction_date: date
    window_days: int = 7
    manager: str | None = None
    villages: tuple[str, ...] = ()

    def __post_init__(self):
        if not self.title.strip() or not self.step_id.strip():
            raise ValueError("Укажите название инструктажа и навык")
        if not 1 <= self.window_days <= 90:
            raise ValueError("Окно наблюдения: от 1 до 90 дней")

    @property
    def before(self):
        return self.instruction_date - timedelta(days=self.window_days), self.instruction_date - timedelta(days=1)

    @property
    def after(self):
        return self.instruction_date, self.instruction_date + timedelta(days=self.window_days - 1)


def _connection(path=None):
    conn = sqlite3.connect(path or ROOT / "store.sqlite")
    conn.execute("""CREATE TABLE IF NOT EXISTS coaching_sessions (
        session_id TEXT PRIMARY KEY, title TEXT NOT NULL, step_id TEXT NOT NULL,
        instruction_date TEXT NOT NULL, window_days INTEGER NOT NULL,
        manager TEXT, villages TEXT NOT NULL)""")
    return conn


def save_session(*, title: str, step_id: str, instruction_date: date, window_days=7,
                 manager=None, villages=(), path=None) -> CoachingSession:
    session = CoachingSession(uuid.uuid4().hex, title.strip(), step_id, instruction_date,
                              window_days, manager, tuple(sorted(set(villages))))
    conn = _connection(path)
    try:
        with conn:
            conn.execute("INSERT INTO coaching_sessions VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (session.session_id, session.title, step_id, instruction_date.isoformat(),
                          window_days, manager, json.dumps(session.villages, ensure_ascii=False)))
    finally:
        conn.close()
    return session


def load_sessions(path=None) -> list[CoachingSession]:
    conn = _connection(path)
    try:
        rows = conn.execute("SELECT * FROM coaching_sessions ORDER BY instruction_date DESC, session_id").fetchall()
    finally:
        conn.close()
    return [CoachingSession(r[0], r[1], r[2], date.fromisoformat(r[3]), r[4], r[5], tuple(json.loads(r[6]))) for r in rows]


@dataclass
class Cohort:
    total: int = 0
    done: int = 0
    partial: int = 0
    missed: int = 0
    unknown: int = 0
    not_applicable: int = 0
    confirmed: int = 0
    confirmed_gaps: int = 0
    dismissed: int = 0
    # date, visit, status, review. Explicit denominators are exported with rows.
    rows: list[dict] = field(default_factory=list)

    @property
    def assessed(self):
        return self.done + self.partial + self.missed

    @property
    def model_gap_rate(self):
        return 100 * (self.partial + self.missed) / self.assessed if self.assessed else None

    @property
    def reviewed_gap_rate(self):
        return 100 * self.confirmed_gaps / self.confirmed if self.confirmed else None

    @property
    def review_coverage(self):
        return 100 * (self.confirmed + self.dismissed) / self.assessed if self.assessed else None


@dataclass
class CoachingReport:
    before: Cohort
    after: Cohort
    no_date: int
    missing_analysis: int
    messages: list[str]


def monitor_session(session: CoachingSession, shifts: list[Shift], analyses: list[VisitAnalysis],
                    *, reviews: dict[tuple[str, str], str] | None = None) -> CoachingReport:
    """Caller supplies only reviews matching current transcript/analysis fingerprints."""
    reviews = reviews or {}
    by_id = {a.visit_id: a for a in analyses}
    if len(by_id) != len(analyses):
        raise ValueError("Повторяются разборы консультаций")
    before, after = Cohort(), Cohort()
    no_date = missing = 0
    seen = set()
    for shift in shifts:
        if session.villages and (shift.village or "Не указано") not in session.villages:
            continue
        try:
            day = date.fromisoformat(shift.date or "")
        except ValueError:
            no_date += sum(not session.manager or v.manager == session.manager for v in shift.visits)
            continue
        cohort = before if session.before[0] <= day <= session.before[1] else (
            after if session.after[0] <= day <= session.after[1] else None)
        if cohort is None:
            continue
        for visit in shift.visits:
            if session.manager and visit.manager != session.manager:
                continue
            if visit.visit_id in seen:
                raise ValueError("В выборке повторяется консультация")
            seen.add(visit.visit_id)
            analysis = by_id.get(visit.visit_id)
            if analysis is None:
                missing += 1
                continue
            if analysis.outcome.label in {"not_a_visit", "no_business"} and session.step_id != "wrap_offtopic":
                continue
            if analysis.outcome.label == "not_a_visit":
                continue
            items = [x for x in analysis.checklist if x.step_id == session.step_id]
            if len(items) > 1:
                raise ValueError("Навык повторяется в разборе")
            status = items[0].status if items else "unknown"
            cohort.total += 1
            setattr(cohort, status, getattr(cohort, status) + 1)
            decision = reviews.get((visit.visit_id, session.step_id))
            if status in {"done", "partial", "missed"}:
                if decision == "confirmed":
                    cohort.confirmed += 1
                    cohort.confirmed_gaps += status in {"partial", "missed"}
                elif decision == "dismissed":
                    # A dismissed finding is NOT evidence the skill was done.
                    cohort.dismissed += 1
            cohort.rows.append({"date": day.isoformat(), "visit_id": visit.visit_id,
                                "manager": visit.manager, "village": shift.village,
                                "period": "before" if cohort is before else "after",
                                "status": status, "review": decision or "unreviewed"})
    messages = ["Сравнение описательное: оно не доказывает эффект инструктажа или рост продаж."]
    if min(before.assessed, after.assessed) < 5:
        messages.append("Малая выборка: менее 5 оценённых консультаций хотя бы в одном периоде.")
    if not after.assessed:
        messages.append("После инструктажа пока нет оценённых применимых консультаций.")
    if not before.assessed:
        messages.append("До инструктажа нет оценённых применимых консультаций.")
    if min(before.confirmed, after.confirmed) < 5:
        messages.append("Для сравнения по проверенным оценкам недостаточно подтверждений с обеих сторон. Проверяйте и выполненные шаги.")
    if no_date or missing:
        messages.append(f"Без корректной даты: {no_date}; без разбора в выбранных окнах: {missing}.")
    return CoachingReport(before, after, no_date, missing, messages)
