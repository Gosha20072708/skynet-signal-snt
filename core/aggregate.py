from __future__ import annotations

from collections import Counter, defaultdict

from core.models import (
    GoodMove,
    PlanItem,
    ReasonStat,
    ShiftSummary,
    StepGap,
    VisitAnalysis,
)


STEP_NAMES = {
    "greeting": "Приветствие и представление",
    "identify": "Имя посетителя",
    "address": "Адрес подключения",
    "account_check": "Проверка в системе",
    "problem": "Суть обращения",
    "needs": "Выявление потребностей",
    "offer": "Конкретное предложение",
    "cost_clarity": "Прозрачная стоимость",
    "subscription": "Абонемент для сезонности",
    "objection": "Работа с возражением",
    "ticket": "Регистрация заявки",
    "contact": "Контакт для обратной связи",
    "referral_capture": "Реферальный контакт",
    "wrap_offtopic": "Разговор не по делу",
    "summary": "Итог и следующий шаг",
}

REASON_NAMES = {
    "price_total": "Общая стоимость без объяснения",
    "think_later": "Посетитель решил подумать",
    "price": "Возражение по цене",
    "timing": "Не устраивают сроки",
    "trust": "Недостаток доверия",
    "competitor": "Выбор конкурента",
    "no_clear_next_step": "Нет понятного следующего шага",
    "unknown": "Причина не установлена",
}


def aggregate_shift(
    shift_id: str,
    analyses: list[VisitAnalysis],
    *,
    manager_by_visit: dict[str, str] | None = None,
    dismissed_findings: set[tuple[str, str]] | None = None,
) -> ShiftSummary:
    outcome_counts = Counter(item.outcome.label for item in analyses)
    mood_trends = Counter(
        item.mood.trend for item in analyses if item.mood is not None
    )
    worsened = [
        item.visit_id
        for item in analyses
        if item.mood is not None and item.mood.trend == "worsened"
    ]
    gap_visits: dict[str, list[str]] = defaultdict(list)
    reason_visits: dict[str, list[str]] = defaultdict(list)
    good_moves: list[GoodMove] = []
    manager_gaps: dict[str, Counter] = defaultdict(Counter)
    manager_by_visit = manager_by_visit or {}
    dismissed_findings = dismissed_findings or set()

    for analysis in analyses:
        for item in analysis.checklist:
            if (
                item.status in {"missed", "partial"}
                and (analysis.visit_id, item.step_id) not in dismissed_findings
            ):
                gap_visits[item.step_id].append(analysis.visit_id)
                manager = manager_by_visit.get(analysis.visit_id, "Не указан")
                manager_gaps[manager][item.step_id] += 1
        for reason in analysis.refusal_reasons:
            reason_visits[reason.code].append(analysis.visit_id)
        good_moves.extend(analysis.good_moves[:2])

    step_gaps = sorted(
        (
            StepGap(step_id=step_id, count=len(visits), visit_ids=visits)
            for step_id, visits in gap_visits.items()
        ),
        key=lambda item: (-item.count, item.step_id),
    )
    top_reasons = sorted(
        (
            ReasonStat(code=code, count=len(visits), visit_ids=visits)
            for code, visits in reason_visits.items()
        ),
        key=lambda item: (-item.count, item.code),
    )

    plan: list[PlanItem] = []
    for priority, gap in enumerate(step_gaps[:3], start=1):
        name = STEP_NAMES.get(gap.step_id, gap.step_id)
        plan.append(
            PlanItem(
                priority=priority,
                pattern=f"Этап «{name}» пропущен или выполнен частично в {gap.count} консультациях.",
                business_impact="Посетитель получает менее убедительное и менее конкретное предложение.",
                action=f"На следующей смене использовать короткий чек-лист этапа «{name}» в каждой консультации.",
                target_metric=f"Доля полностью выполненного этапа «{name}» — не ниже 80%.",
                visit_ids=gap.visit_ids,
            )
        )

    if not plan and analyses:
        plan.append(
            PlanItem(
                priority=1,
                pattern="Критических повторяющихся пропусков не найдено.",
                business_impact="Текущий сценарий консультации работает стабильно.",
                action="Закрепить удачные формулировки и проверить результат на следующей смене.",
                target_metric="Сохранить выполнение сценария не ниже текущего уровня.",
                visit_ids=[item.visit_id for item in analyses],
            )
        )

    total = len(analyses)
    # Конверсию считаем только по тем, кто пришёл по делу. Человек, зашедший
    # поговорить про клубнику, не мог оформить заявку, и считать его в знаменателе
    # значит занижать работу менеджера тем сильнее, чем больше болтунов зашло.
    countable = [
        item for item in analyses
        if item.outcome.label not in ("no_business", "not_a_visit")
    ]
    successes = sum(
        outcome_counts[label]
        for label in ("application", "ticket", "resolved_onsite")
    )
    completion = (
        round(sum(item.completion_percent for item in analyses) / total)
        if total
        else 0
    )

    return ShiftSummary(
        shift_id=shift_id,
        total_visits=total,
        outcome_counts=dict(outcome_counts),
        conversion_percent=(
            round(100 * successes / len(countable)) if countable else 0
        ),
        average_script_completion=completion,
        step_gaps=step_gaps,
        manager_gap_matrix={
            manager: dict(counts) for manager, counts in manager_gaps.items()
        },
        top_refusal_reasons=top_reasons,
        good_moves=good_moves[:5],
        next_shift_plan=plan,
        mood_trends=dict(mood_trends),
        worsened_visits=worsened,
    )
