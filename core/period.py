from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from typing import Iterable

from core.models import Shift, Visit


def shift_date(shift: Shift) -> date | None:
    if not shift.date:
        return None
    try:
        return date.fromisoformat(shift.date)
    except ValueError:
        return None


def select_shifts_for_period(
    shifts: Iterable[Shift],
    start: date,
    end: date,
    *,
    villages: set[str] | None = None,
    managers: set[str] | None = None,
) -> list[Shift]:
    if end < start:
        start, end = end, start
    result: list[Shift] = []
    for shift in shifts:
        value = shift_date(shift)
        if value is None or not start <= value <= end:
            continue
        if villages and (shift.village or "Не указано") not in villages:
            continue
        if managers and shift.manager not in managers:
            continue
        result.append(shift)
    return sorted(result, key=lambda item: (shift_date(item) or date.min, item.shift_id))


@dataclass(frozen=True)
class AnalysisScope:
    scope_id: str
    title: str
    subtitle: str
    shifts: tuple[Shift, ...]

    @property
    def visits(self) -> list[Visit]:
        return [visit for shift in self.shifts for visit in shift.visits]

    @property
    def visit_by_id(self) -> dict[str, Visit]:
        return {visit.visit_id: visit for visit in self.visits}

    @property
    def manager_by_visit(self) -> dict[str, str]:
        return {visit.visit_id: visit.manager for visit in self.visits}

    @property
    def shift_by_visit(self) -> dict[str, Shift]:
        return {
            visit.visit_id: shift
            for shift in self.shifts
            for visit in shift.visits
        }


def build_scope(shifts: Iterable[Shift]) -> AnalysisScope:
    ordered = tuple(
        sorted(shifts, key=lambda item: (shift_date(item) or date.min, item.shift_id))
    )
    if not ordered:
        raise ValueError("Для анализа не выбрано ни одной смены.")

    digest = sha256("|".join(item.shift_id for item in ordered).encode()).hexdigest()[:12]
    dates = [value for item in ordered if (value := shift_date(item)) is not None]
    villages = sorted({item.village or "Не указано" for item in ordered})
    managers = sorted({item.manager for item in ordered})

    if len(ordered) == 1:
        shift = ordered[0]
        title = shift.village or shift.shift_id
        subtitle = " · ".join(
            value
            for value in (shift.date, f"Менеджер: {shift.manager}")
            if value
        )
    else:
        if dates:
            period = (
                dates[0].strftime("%d.%m.%Y")
                if dates[0] == dates[-1]
                else f"{dates[0]:%d.%m.%Y} — {dates[-1]:%d.%m.%Y}"
            )
        else:
            period = "выбранные смены"
        title = f"Аналитика периода: {period}"
        subtitle = (
            f"{len(ordered)} смен · {len(villages)} СНТ · "
            f"{len(managers)} менеджеров"
        )

    return AnalysisScope(
        scope_id=f"scope-{digest}",
        title=title,
        subtitle=subtitle,
        shifts=ordered,
    )
