"""Learning screens; importing this module does not execute a Streamlit app."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from core.coaching import load_sessions, monitor_session, save_session
from core.comparison import explain_pair, find_pairs
from core.decisions import analysis_fingerprint, delete_decision, load_decisions, save_decision
from core.period import AnalysisScope
from core.models import VisitAnalysis
from llm.client import AIStudioClient, AIStudioError


def _quote(visit, indices):
    turns = {t.idx: t for t in visit.turns}
    for idx in dict.fromkeys(indices):
        turn = turns.get(idx)
        if turn is not None:
            time = f" · {turn.t_start:.1f} с" if turn.t_start is not None else ""
            st.caption(f"Реплика {idx} · {turn.speaker}{time}")
            st.text(turn.text)


def render_comparisons(scope: AnalysisScope, analyses: list[VisitAnalysis], names: dict, outcomes: dict):
    st.markdown("### Похожие запросы, разные итоги")
    st.caption("Кандидаты подбираются по словам посетителей, общим темам и условиям. Это не вероятность продажи и не доказательство причин отказа.")
    pairs = find_pairs(scope.visits, analyses, coverage_by_visit={
        vid: shift.coverage for vid, shift in scope.shift_by_visit.items()})
    if not pairs:
        st.info("В этой выборке нет достаточно похожих консультаций с разными исходами. Добавьте смены с сопоставимыми запросами. Обратный звонок пока не считается продажей.")
        return
    by_id = {a.visit_id: a for a in analyses}
    pair = st.selectbox("Пара для обучения", pairs,
                        format_func=lambda p: f"{p.first_id} ↔ {p.second_id} · {', '.join(p.shared_topics)}")
    first, second = scope.visit_by_id[pair.first_id], scope.visit_by_id[pair.second_id]
    a, b = by_id[first.visit_id], by_id[second.visit_id]
    st.write("Общие темы: " + ", ".join(pair.shared_topics))
    for warning in pair.differences:
        st.caption(warning)
    c1, c2 = st.columns(2)
    for column, visit, analysis in ((c1, first, a), (c2, second, b)):
        shift = scope.shift_by_visit[visit.visit_id]
        with column:
            st.markdown(f"**{visit.manager} · {shift.date or 'дата неизвестна'}**")
            st.write(shift.village or "СНТ неизвестно")
            st.write("Итог по разговору: " + outcomes.get(analysis.outcome.label, analysis.outcome.label))
            _quote(visit, analysis.outcome.evidence)
    st.markdown("#### Различия по проверяемым действиям")
    right = {x.step_id: x for x in b.checklist}
    assessed = {"done", "partial", "missed"}
    differences = [x for x in a.checklist if x.step_id in right and
                   x.status in assessed and right[x.step_id].status in assessed and
                   x.status != right[x.step_id].status]
    if not differences:
        st.info("По доступным оценкам чек-листа различий не найдено. Разные исходы сами по себе не объясняют причину.")
    for item in differences:
        with st.expander(names.get(item.step_id, item.step_id)):
            left_col, right_col = st.columns(2)
            for column, visit, entry in ((left_col, first, item), (right_col, second, right[item.step_id])):
                with column:
                    st.write(f"{visit.manager}: {entry.status}")
                    st.text(entry.comment)
                    _quote(visit, entry.evidence)
                    if not entry.evidence:
                        st.caption("Оценка пропуска относится ко всей записи; отдельной реплики-основания нет.")
    # The explanation is bound to both source versions, not just their IDs.
    result_key = "pair-explanation-" + analysis_fingerprint(first, a) + analysis_fingerprint(second, b)
    if st.button("Проверить сопоставимость и разобрать с GigaChat", key="explain-pair"):
        try:
            with st.spinner("Проверяем сопоставимость и ссылки на реплики…"):
                st.session_state[result_key] = explain_pair(first, second, a, b, client=AIStudioClient())
        except (AIStudioError, ValueError) as exc:
            st.error(str(exc))
    explanation = st.session_state.get(result_key)
    if explanation is not None:
        (st.info if explanation.comparable else st.warning)(explanation.summary)
        for observation in explanation.observations:
            st.write(observation.text)
            l, r = st.columns(2)
            with l:
                _quote(first, observation.first_evidence)
            with r:
                _quote(second, observation.second_evidence)
        for limitation in explanation.limitations:
            st.caption(limitation)


def _percent(value):
    return "Нет данных" if value is None else f"{value:.1f}%"


def render_coaching(scope: AnalysisScope, analyses: list[VisitAnalysis], names: dict):
    st.markdown("### Наблюдение после инструктажа")
    st.caption("Расчёт использует только загруженные и проанализированные смены текущей выборки. Дата инструктажа включается в период «после»; окна имеют одинаковую длину.")
    st.caption("Проверки относятся к текущей версии разговора и разбора. После их изменения оценки нужно проверить заново.")
    managers = sorted({v.manager for v in scope.visits})
    villages = sorted({s.village or "Не указано" for s in scope.shifts})
    with st.expander("Записать новый инструктаж"):
        with st.form("create-coaching"):
            title = st.text_input("Тема инструктажа", placeholder="Например, объяснение первого платежа")
            skill = st.selectbox("Навык", list(names), format_func=lambda s: names[s])
            manager = st.selectbox("Кому", [None, *managers], format_func=lambda x: x or "Вся команда")
            sites = st.multiselect("СНТ инструктажа", villages, default=villages)
            day = st.date_input("Дата инструктажа", value=datetime.now(ZoneInfo("Europe/Moscow")).date())
            days = st.number_input("Дней в каждом окне", min_value=1, max_value=90, value=7)
            if st.form_submit_button("Сохранить инструктаж"):
                if not sites:
                    st.error("Выберите хотя бы одно СНТ.")
                else:
                    try:
                        save_session(title=title, step_id=skill, instruction_date=day,
                                     window_days=int(days), manager=manager, villages=sites)
                        st.success("Инструктаж сохранён. Выберите его ниже.")
                    except ValueError as exc:
                        st.error(str(exc))
    sessions = load_sessions()
    if not sessions:
        st.info("Пока нет записанных инструктажей. Добавьте тему, навык и дату. Учебные смены не означают, что инструктаж действительно проводился.")
        return
    session = st.selectbox("Инструктаж", sessions,
                           format_func=lambda x: f"{x.instruction_date:%d.%m.%Y} · {x.title} · {x.manager or 'вся команда'}")
    fingerprints = {a.visit_id: analysis_fingerprint(scope.visit_by_id[a.visit_id], a) for a in analyses}
    reviews = load_decisions(set(fingerprints), fingerprints=fingerprints)
    report = monitor_session(session, list(scope.shifts), analyses, reviews=reviews)
    st.write(f"Навык: **{names.get(session.step_id, session.step_id)}**. "
             f"До: {session.before[0]:%d.%m.%Y}–{session.before[1]:%d.%m.%Y}. "
             f"После: {session.after[0]:%d.%m.%Y}–{session.after[1]:%d.%m.%Y}.")
    for message in report.messages:
        st.caption(message)
    rows = []
    for label, cohort in (("До", report.before), ("После", report.after)):
        rows.append({"Период": label, "Оценено": cohort.assessed, "Выполнено": cohort.done,
                     "Частично": cohort.partial, "Пропущено": cohort.missed,
                     "Недостаточно данных": cohort.unknown, "Не применимо": cohort.not_applicable,
                     "Требует доработки · модель": _percent(cohort.model_gap_rate),
                     "Подтверждено оценок": cohort.confirmed, "Оспорено": cohort.dismissed,
                     "Проверено": _percent(cohort.review_coverage),
                     "Требует доработки · проверенные": _percent(cohort.reviewed_gap_rate)})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.caption("Частично и пропущено считаются требующими доработки. Проверенная частота = подтверждённые partial/missed ÷ все подтверждённые done/partial/missed. Оспоренные оценки исключены, а не засчитаны выполненными.")
    all_rows = report.before.rows + report.after.rows
    if all_rows:
        daily = pd.DataFrame(all_rows)
        with st.expander("Состав выборок по менеджерам и СНТ"):
            st.caption("Разный состав посетителей и точек может объяснять изменение показателя. Для более сопоставимого наблюдения выберите одного менеджера и одинаковые СНТ.")
            composition = daily.groupby(["period", "manager", "village"], dropna=False).size().rename("Консультаций").reset_index()
            composition["period"] = composition["period"].map({"before": "До", "after": "После"})
            st.dataframe(composition.rename(columns={"period": "Период", "manager": "Менеджер", "village": "СНТ"}), hide_index=True, use_container_width=True)
        daily["needs_work"] = daily.status.isin(["partial", "missed"])
        daily = daily[daily.status.isin(["done", "partial", "missed"])]
        if not daily.empty:
            grouped = daily.groupby("date").agg(consultations=("visit_id", "count"), needs_work=("needs_work", "sum"))
            grouped["Доля требующих доработки, %"] = grouped.needs_work / grouped.consultations * 100
            st.line_chart(grouped[["Доля требующих доработки, %"]])
            st.dataframe(grouped.rename(columns={"consultations": "Оценено", "needs_work": "Требует доработки"}), use_container_width=True)
    st.markdown("#### Проверить оценки выбранного навыка")
    if all_rows:
        vid = st.selectbox("Консультация для проверки", [r["visit_id"] for r in all_rows],
                          format_func=lambda x: f"{x} · {scope.visit_by_id[x].manager}")
        analysis = next(a for a in analyses if a.visit_id == vid)
        visit = scope.visit_by_id[vid]
        entry = next((x for x in analysis.checklist if x.step_id == session.step_id), None)
        if entry is not None:
            st.write(f"Оценка модели: **{entry.status}**")
            st.text(entry.comment)
            _quote(visit, entry.evidence)
            with st.expander("Весь исходный разговор"):
                _quote(visit, [t.idx for t in visit.turns])
            if entry.status in {"done", "partial", "missed"}:
                st.caption("Подтверждайте и выполненные шаги: проверка только ошибок искажает результат.")
                st.write("Решение: " + {"confirmed": "оценка подтверждена", "dismissed": "оценка оспорена"}.get(reviews.get((vid, session.step_id)), "не проверено"))
                c1, c2, c3 = st.columns(3)
                if c1.button("Оценка верна", key="coach-confirm"):
                    save_decision(vid, session.step_id, "confirmed", fingerprint=fingerprints[vid]); st.rerun()
                if c2.button("Оспорить оценку", key="coach-dismiss"):
                    save_decision(vid, session.step_id, "dismissed", fingerprint=fingerprints[vid]); st.rerun()
                if c3.button("Сбросить проверку", key="coach-reset"):
                    delete_decision(vid, session.step_id, fingerprint=fingerprints[vid]); st.rerun()
    export = {"session": asdict(session), "report": asdict(report)}
    st.download_button("Скачать наблюдение JSON", json.dumps(export, ensure_ascii=False, indent=2, default=str),
                       file_name=f"coaching-{session.session_id}.json", mime="application/json")


def render_learning(scope, analyses, names, outcomes):
    st.markdown("## Обучение команды")
    pairs_tab, coaching_tab = st.tabs(["Сравнение разговоров", "После инструктажа"])
    with pairs_tab:
        render_comparisons(scope, analyses, names, outcomes)
    with coaching_tab:
        render_coaching(scope, analyses, names)
