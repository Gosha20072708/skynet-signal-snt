from __future__ import annotations

import json
import sys
import tempfile
from datetime import date
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audio.structure import structure_transcription
from audio.transcribe import transcribe_audio, visit_from_transcription
from core.aggregate import REASON_NAMES, STEP_NAMES, aggregate_shift
from core.analyze_visit import analyze_visit
from core.data import list_shift_paths, load_catalog, load_script, load_shift
from core.decisions import analysis_fingerprint, delete_decision, load_decisions, save_decision
from core.results import load_result, save_result
from app.learning_views import render_learning
from core.models import Shift, Visit, VisitAnalysis
from core.period import AnalysisScope, build_scope, select_shifts_for_period, shift_date
from llm.client import AIStudioClient, AIStudioError


OUTCOME_NAMES = {
    "application": "Заявка",
    "ticket": "Обращение зарегистрировано",
    "resolved_onsite": "Решено на месте",
    "promised_callback": "Обещан обратный звонок",
    "thinking": "Клиент думает",
    "rejected": "Отказ",
    "churn_risk": "Риск ухода",
    "no_business": "Не по делу",
    "not_a_visit": "Это не консультация",
}
RISK_NAMES = {"low": "Низкий", "medium": "Средний", "high": "Высокий"}
STATUS_NAMES = {
    "done": "Выполнено",
    "partial": "Частично",
    "missed": "Пропущено",
    "not_applicable": "Не применимо",
    "unknown": "Недостаточно данных",
}
RISK_ORDER = {"high": 0, "medium": 1, "low": 2}


st.set_page_config(
    page_title="SkyNet Signal",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(
    """
    <style>
    :root {--signal-ink:#102033; --signal-blue:#1769e0; --signal-lime:#c9f000;
        --signal-line:#dce4ec; --signal-muted:#657389; --signal-paper:#f3f6f8;}
    .stApp {background: var(--signal-paper); color: var(--signal-ink);}
    header[data-testid="stHeader"] {height:0; background:transparent;}
    header[data-testid="stHeader"] [data-testid="stToolbar"],
    [data-testid="stDecoration"] {display:none;}
    .block-container {padding-top: 1.2rem; padding-bottom: 4rem; max-width: 1440px;}
    [data-testid="stSidebar"] {background: #102033;}
    [data-testid="stSidebarContent"] {padding-left:1rem; padding-right:1rem;}
    [data-testid="stSidebar"] * {color: #eef5fa;}
    [data-testid="stSidebar"] input, [data-testid="stSidebar"] textarea {
        color: #102033 !important;}
    [data-testid="stSidebar"] [data-baseweb="select"] * {color: #102033;}
    [data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {font-weight: 700;}
    [data-testid="stMetric"] {background: white; border: 1px solid var(--signal-line);
        padding: 17px 18px; border-radius: 16px; min-height: 128px;}
    [data-testid="stMetric"] label {color: var(--signal-muted) !important;}
    [data-testid="stMetricValue"] {color: var(--signal-ink) !important;
        font-weight: 850; letter-spacing: -.04em;}
    .signal-brand {display:flex; align-items:center; gap:12px; margin:4px 0 22px;}
    .signal-logo {display:grid; place-items:center; width:38px; height:38px;
        border-radius:11px; background:var(--signal-lime); color:#102033;
        font-weight:900; font-size:19px;}
    .signal-brand strong {font-size:21px; letter-spacing:-.03em;}
    .scope-kicker {color:var(--signal-blue); font-size:12px; font-weight:850;
        letter-spacing:.11em; text-transform:uppercase;}
    .scope-title {margin:5px 0 3px; font-size:clamp(30px,4vw,52px); line-height:1.02;
        letter-spacing:-.055em; font-weight:850;}
    .scope-subtitle {color:var(--signal-muted); font-size:14px;}
    .signal-hero {display:grid; grid-template-columns:minmax(0,1.5fr) minmax(230px,.55fr);
        overflow:hidden; margin:18px 0; background:white; border:1px solid var(--signal-line);
        border-radius:20px;}
    .signal-hero-copy {padding:30px;}
    .signal-hero-copy h2 {margin:12px 0 9px; max-width:830px; font-size:clamp(25px,3vw,40px);
        line-height:1.08; letter-spacing:-.045em;}
    .signal-hero-copy p {max-width:760px; color:var(--signal-muted); line-height:1.58;}
    .signal-hero-score {display:flex; flex-direction:column; justify-content:center;
        padding:28px; color:white; background:linear-gradient(150deg,#1769e0,#073e91);}
    .signal-hero-score strong {font-size:54px; letter-spacing:-.06em;}
    .status-pill {display:inline-flex; align-items:center; width:max-content; padding:6px 10px;
        border-radius:999px; font-size:12px; font-weight:800;}
    .status-pill.red {color:#b42338; background:#fff0f2;}
    .status-pill.green {color:#067647; background:#e9f8f1;}
    .status-pill.amber {color:#9a6700; background:#fff7df;}
    .signal-panel {padding:23px; background:white; border:1px solid var(--signal-line);
        border-radius:18px;}
    .signal-panel h3 {margin:4px 0 16px; font-size:21px; letter-spacing:-.02em;}
    .issue-row {display:grid; grid-template-columns:38px 1fr auto; gap:13px; align-items:center;
        padding:14px 0; border-top:1px solid #edf1f5;}
    .issue-row:first-of-type {border-top:0;}
    .issue-rank {display:grid; place-items:center; width:34px; height:34px; color:white;
        background:#102033; border-radius:10px; font-weight:850;}
    .issue-row b {display:block; margin-bottom:3px;}
    .issue-row small {color:var(--signal-muted);}
    .plan-card {margin:12px 0; padding:20px 22px; background:white;
        border:1px solid var(--signal-line); border-left:5px solid var(--signal-blue);
        border-radius:15px;}
    .plan-card h3 {margin:7px 0 10px; font-size:19px;}
    .plan-card p {margin:7px 0; color:#405166;}
    .evidence-turn {margin:8px 0; padding:12px 14px; background:#fff8dc;
        border:1px solid #efc84d; border-left:4px solid #efb900; border-radius:12px;}
    .regular-turn {margin:8px 0; padding:12px 14px; background:white;
        border:1px solid var(--signal-line); border-radius:12px;}
    .review-row {margin:9px 0; padding:14px; background:white;
        border:1px solid var(--signal-line); border-radius:13px;}
    .review-row.dismissed {opacity:.68; background:#f5f7f9;}
    div[data-testid="stSegmentedControl"] {margin:5px 0 18px;}
    div[data-testid="stSegmentedControl"] button {font-weight:800;}
    .stButton > button[kind="primary"] {background:var(--signal-blue); border-color:var(--signal-blue);}
    @media (max-width: 850px) {
        .signal-hero {grid-template-columns:1fr;}
        .signal-hero-score {min-height:180px;}
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def format_shift(shift: Shift) -> str:
    return " · ".join(
        value
        for value in (
            shift.date or "без даты",
            shift.village or shift.shift_id,
            shift.manager,
            f"{len(shift.visits)} консультаций",
        )
        if value
    )


def load_saved_shift(shift: Shift, *, script=None, catalog=None) -> list[VisitAnalysis] | None:
    return load_result(shift, script=script, catalog=catalog)


def analyze_visits(visits: list[Visit], *, force: bool = False, script=None, catalog=None) -> list[VisitAnalysis]:
    if not visits:
        return []
    client = AIStudioClient()
    script = script if script is not None else load_script()
    catalog = catalog if catalog is not None else load_catalog()
    progress = st.progress(0, text="Подготавливаем консультации…")
    results: list[VisitAnalysis] = []
    for index, visit in enumerate(visits, start=1):
        progress.progress(
            (index - 1) / len(visits),
            text=f"Анализируем консультацию {index} из {len(visits)}",
        )
        results.append(
            analyze_visit(
                visit,
                client=client,
                script=script,
                catalog=catalog,
                force=force,
            )
        )
    progress.progress(1.0, text="Анализ завершён")
    return results


def resolve_scope(scope: AnalysisScope, *, force: bool = False) -> list[VisitAnalysis]:
    script, catalog = load_script(), load_catalog()
    results: dict[str, VisitAnalysis] = {}
    pending: list[Visit] = []
    for shift in scope.shifts:
        saved = None if force else load_saved_shift(shift, script=script, catalog=catalog)
        if saved is None:
            pending.extend(shift.visits)
        else:
            results.update({item.visit_id: item for item in saved})
    for item in analyze_visits(pending, force=force, script=script, catalog=catalog):
        results[item.visit_id] = item
    for shift in scope.shifts:
        save_result(shift, [results[v.visit_id] for v in shift.visits], script=script, catalog=catalog)
    return [results[visit.visit_id] for visit in scope.visits]


def parse_uploaded_transcript(uploaded) -> Shift:
    payload = json.loads(uploaded.getvalue().decode("utf-8-sig"))
    if "visits" in payload:
        return Shift.model_validate(payload)
    visit = Visit.model_validate(payload)
    return Shift(shift_id=visit.shift_id, manager=visit.manager, visits=[visit])


def load_saved_audio_demo() -> tuple[AnalysisScope, list[VisitAnalysis]]:
    payload = json.loads(
        (ROOT / "demo" / "demo_consultation_analysis.json").read_text(encoding="utf-8")
    )
    visit = Visit.model_validate(payload["visit"])
    analysis = VisitAnalysis.model_validate(payload["analysis"])
    shift = Shift(
        shift_id="demo-audio",
        village="Демонстрационная аудиозапись",
        manager=visit.manager,
        visits=[visit],
    )
    return build_scope([shift]), [analysis]


def scope_summary(scope: AnalysisScope, analyses: list[VisitAnalysis]):
    decisions = load_decisions(set(scope.visit_by_id), fingerprints={
        a.visit_id: analysis_fingerprint(scope.visit_by_id[a.visit_id], a) for a in analyses})
    dismissed = {key for key, value in decisions.items() if value == "dismissed"}
    summary = aggregate_shift(
        scope.scope_id,
        analyses,
        manager_by_visit=scope.manager_by_visit,
        dismissed_findings=dismissed,
    )
    return summary, decisions


def render_scope_header(scope: AnalysisScope, analyses: list[VisitAnalysis]) -> str:
    st.markdown(
        '<div class="signal-brand"><span class="signal-logo">⌁</span>'
        "<strong>SkyNet Signal</strong></div>",
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<div class="scope-kicker">Разбор завершён · P1</div>'
        f'<div class="scope-title">{escape(scope.title)}</div>'
        f'<div class="scope-subtitle">{escape(scope.subtitle)} · '
        f"{len(analyses)} консультаций</div>",
        unsafe_allow_html=True,
    )
    return st.segmented_control(
        "Раздел",
        ["Обзор", "Консультации", "План действий", "Обучение"],
        default="Обзор",
        label_visibility="collapsed",
    )


def render_overview(scope: AnalysisScope, analyses: list[VisitAnalysis]) -> None:
    summary, decisions = scope_summary(scope, analyses)
    top_gap = summary.step_gaps[0] if summary.step_gaps else None
    if top_gap:
        name = STEP_NAMES.get(top_gap.step_id, top_gap.step_id)
        headline = f"«{name}» требует внимания в {top_gap.count} консультациях"
        description = (
            "Это наиболее частая повторяющаяся точка роста в выбранном периоде. "
            "Откройте консультации, чтобы проверить вывод по исходным репликам."
        )
    else:
        headline = "Повторяющихся провалов сценария не найдено"
        description = "Показатели стабильны; закрепите удачные формулировки команды."

    positive = sum(
        summary.outcome_counts.get(label, 0)
        for label in ("application", "ticket", "resolved_onsite")
    )
    st.markdown(
        f"""
        <section class="signal-hero">
          <div class="signal-hero-copy">
            <span class="status-pill red">Требует внимания</span>
            <h2>{escape(headline)}</h2>
            <p>{escape(description)}</p>
          </div>
          <div class="signal-hero-score">
            <span>Положительный результат</span>
            <strong>{summary.conversion_percent}%</strong>
            <small>{positive} из {summary.total_visits} консультаций</small>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Консультаций", summary.total_visits)
    m2.metric("Смен в выборке", len(scope.shifts))
    m3.metric("Выполнение сценария", f"{summary.average_script_completion}%")
    m4.metric("Высокий риск", sum(item.risk_level == "high" for item in analyses))

    left, right = st.columns([1.25, 0.75])
    with left:
        st.markdown('<div class="signal-panel">', unsafe_allow_html=True)
        st.markdown(
            '<div class="scope-kicker">Приоритеты</div><h3>Главные точки роста</h3>',
            unsafe_allow_html=True,
        )
        if summary.step_gaps:
            for index, item in enumerate(summary.step_gaps[:5], start=1):
                name = STEP_NAMES.get(item.step_id, item.step_id)
                percent = round(100 * item.count / summary.total_visits) if summary.total_visits else 0
                st.markdown(
                    f'<div class="issue-row"><span class="issue-rank">{index}</span>'
                    f'<div><b>{escape(name)}</b><small>{item.count} консультаций периода</small></div>'
                    f"<strong>{percent}%</strong></div>",
                    unsafe_allow_html=True,
                )
        else:
            st.success("Повторяющихся пропусков не найдено.")
        st.markdown("</div>", unsafe_allow_html=True)
    with right:
        st.markdown('<div class="signal-panel">', unsafe_allow_html=True)
        st.markdown(
            '<div class="scope-kicker">Риски</div><h3>Проверить первыми</h3>',
            unsafe_allow_html=True,
        )
        risky = sorted(
            (item for item in analyses if item.risk_level == "high"),
            key=lambda item: item.visit_id,
        )[:5]
        for item in risky:
            visit = scope.visit_by_id[item.visit_id]
            shift = scope.shift_by_visit[item.visit_id]
            reason = item.break_point.why if item.break_point else OUTCOME_NAMES.get(item.outcome.label, item.outcome.label)
            st.markdown(
                f"**{escape(shift.date or '')} · {escape(visit.started_at or 'без времени')} · "
                f"{escape(visit.manager)}**  \n:orange[{escape(reason)}]"
            )
        if not risky:
            st.success("Консультаций с высоким риском нет.")
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("### Картина выбранного периода")
    chart_data = pd.DataFrame(
        {
            "Этап": [STEP_NAMES.get(item.step_id, item.step_id) for item in summary.step_gaps],
            "Консультаций": [item.count for item in summary.step_gaps],
        }
    )
    if not chart_data.empty:
        st.bar_chart(chart_data.set_index("Этап"), horizontal=True)

    reviewed = len(decisions)
    st.caption(
        f"Руководителем проверено замечаний: {reviewed}. "
        "Снятые замечания уже исключены из сводки и плана действий."
    )


def render_transcript(visit: Visit, evidence: set[int]) -> None:
    for turn in visit.turns:
        speaker = {"manager": "Менеджер", "visitor": "Посетитель", "unknown": "Речь"}[
            turn.speaker
        ]
        css_class = "evidence-turn" if turn.idx in evidence else "regular-turn"
        marker = "Evidence · " if turn.idx in evidence else ""
        st.markdown(
            f'<div class="{css_class}"><b>{marker}{turn.idx}. {escape(speaker)}:</b> '
            f"{escape(turn.text)}</div>",
            unsafe_allow_html=True,
        )


def render_consultations(scope: AnalysisScope, analyses: list[VisitAnalysis]) -> None:
    decisions = load_decisions(set(scope.visit_by_id), fingerprints={
        a.visit_id: analysis_fingerprint(scope.visit_by_id[a.visit_id], a) for a in analyses})
    analysis_by_id = {item.visit_id: item for item in analyses}

    f1, f2, f3 = st.columns([1, 1, 1.2])
    with f1:
        risks = st.multiselect(
            "Риск",
            options=["high", "medium", "low"],
            default=["high", "medium", "low"],
            format_func=lambda value: RISK_NAMES[value],
        )
    with f2:
        outcomes = st.multiselect(
            "Итог",
            options=list(OUTCOME_NAMES),
            default=list(OUTCOME_NAMES),
            format_func=lambda value: OUTCOME_NAMES[value],
        )
    with f3:
        query = st.text_input("Поиск", placeholder="Менеджер, СНТ, время или ID")

    query_lower = query.strip().lower()
    filtered: list[VisitAnalysis] = []
    for analysis in sorted(analyses, key=lambda item: (RISK_ORDER[item.risk_level], item.visit_id)):
        visit = scope.visit_by_id[analysis.visit_id]
        shift = scope.shift_by_visit[analysis.visit_id]
        haystack = " ".join(
            [analysis.visit_id, visit.manager, shift.village or "", shift.date or "", visit.started_at or ""]
        ).lower()
        if analysis.risk_level in risks and analysis.outcome.label in outcomes and query_lower in haystack:
            filtered.append(analysis)
    if not filtered:
        st.warning("По выбранным фильтрам консультаций нет.")
        return

    selected_id = st.selectbox(
        "Открыть консультацию",
        options=[item.visit_id for item in filtered],
        format_func=lambda value: (
            f"{scope.shift_by_visit[value].date or 'без даты'} · "
            f"{scope.visit_by_id[value].started_at or 'без времени'} · "
            f"{scope.visit_by_id[value].manager} · "
            f"{OUTCOME_NAMES.get(analysis_by_id[value].outcome.label, analysis_by_id[value].outcome.label)}"
        ),
    )
    selected = analysis_by_id[selected_id]
    visit = scope.visit_by_id[selected_id]
    shift = scope.shift_by_visit[selected_id]

    st.markdown(
        f"## {escape(shift.village or shift.shift_id)} · {escape(visit.started_at or 'без времени')}"
    )
    st.caption(
        f"{shift.date or 'Дата не указана'} · менеджер {visit.manager} · "
        f"{OUTCOME_NAMES.get(selected.outcome.label, selected.outcome.label)} · риск {RISK_NAMES[selected.risk_level].lower()}"
    )

    findings_tab, transcript_tab, facts_tab = st.tabs(
        ["Выводы агента", "Расшифровка и evidence", "Проверка фактов"]
    )
    with findings_tab:
        if selected.break_point:
            st.warning(
                f"Точка перелома — реплика {selected.break_point.turn_idx}: "
                f"{selected.break_point.why}"
            )
        gaps = [item for item in selected.checklist if item.status in {"missed", "partial"}]
        if not gaps:
            st.success("Пропущенных или частично выполненных этапов нет.")
        for item in gaps:
            key = (selected.visit_id, item.step_id)
            decision = decisions.get(key)
            css_class = "review-row dismissed" if decision == "dismissed" else "review-row"
            state = {
                "confirmed": "Подтверждено руководителем",
                "dismissed": "Замечание снято",
            }.get(decision, "Ожидает проверки")
            st.markdown(
                f'<div class="{css_class}"><div class="scope-kicker">{escape(state)}</div>'
                f"<b>{escape(STEP_NAMES.get(item.step_id, item.step_id))}</b><br>"
                f"<span>{escape(item.comment)}</span></div>",
                unsafe_allow_html=True,
            )
            c1, c2, c3, _ = st.columns([1, 1, 1, 4])
            with c1:
                if st.button("Подтвердить", key=f"confirm-{selected.visit_id}-{item.step_id}"):
                    save_decision(selected.visit_id, item.step_id, "confirmed", fingerprint=analysis_fingerprint(visit, selected))
                    st.rerun()
            with c2:
                if st.button("Снять", key=f"dismiss-{selected.visit_id}-{item.step_id}"):
                    save_decision(selected.visit_id, item.step_id, "dismissed", fingerprint=analysis_fingerprint(visit, selected))
                    st.rerun()
            with c3:
                if decision and st.button("Сбросить", key=f"reset-{selected.visit_id}-{item.step_id}"):
                    delete_decision(selected.visit_id, item.step_id, fingerprint=analysis_fingerprint(visit, selected))
                    st.rerun()
        if selected.good_moves:
            st.markdown("### Что получилось хорошо")
            for move in selected.good_moves:
                st.success(move.comment)

    with transcript_tab:
        evidence = set(selected.outcome.evidence)
        for item in selected.checklist:
            evidence.update(item.evidence)
        for item in selected.refusal_reasons:
            evidence.update(item.evidence)
        render_transcript(visit, evidence)

    with facts_tab:
        if selected.facts:
            for fact in selected.facts:
                icon = "✅" if fact.status == "correct" else "⚠️"
                st.markdown(
                    f"{icon} **{fact.claim}**  \nОжидалось: {fact.expected or 'нет данных'}"
                )
        else:
            st.info("В этой консультации проверяемых утверждений по каталогу нет.")


def build_memo(scope: AnalysisScope, analyses: list[VisitAnalysis]) -> str:
    summary, decisions = scope_summary(scope, analyses)
    lines = [
        "# Памятка на следующую смену",
        "",
        f"**Период:** {scope.title}",
        f"**Проанализировано:** {summary.total_visits} консультаций, {len(scope.shifts)} смен",
        f"**Положительный результат:** {summary.conversion_percent}%",
        f"**Выполнение сценария:** {summary.average_script_completion}%",
        "",
        "## Приоритеты",
        "",
    ]
    for item in summary.next_shift_plan:
        lines.extend(
            [
                f"### {item.priority}. {item.pattern}",
                "",
                f"- **Действие:** {item.action}",
                f"- **Метрика:** {item.target_metric}",
                f"- **Основание:** {', '.join(item.visit_ids)}",
                "",
            ]
        )
    confirmed = sum(value == "confirmed" for value in decisions.values())
    dismissed = sum(value == "dismissed" for value in decisions.values())
    lines.extend(
        [
            "## Проверка руководителем",
            "",
            f"Подтверждено замечаний: {confirmed}. Снято замечаний: {dismissed}.",
        ]
    )
    return "\n".join(lines)


def render_plan(scope: AnalysisScope, analyses: list[VisitAnalysis]) -> None:
    summary, decisions = scope_summary(scope, analyses)
    top_left, top_right = st.columns([1.4, 0.6])
    with top_left:
        st.markdown("## План следующей смены")
        st.caption(
            "План пересчитывается после того, как руководитель подтверждает "
            "или снимает замечания в разделе консультаций."
        )
    with top_right:
        st.download_button(
            "Скачать памятку .md",
            data=build_memo(scope, analyses),
            file_name=f"skynet-signal-{scope.scope_id}.md",
            mime="text/markdown",
            use_container_width=True,
            type="primary",
        )

    for item in summary.next_shift_plan:
        st.markdown(
            f"""
            <div class="plan-card">
              <div class="scope-kicker">Приоритет {item.priority}</div>
              <h3>{escape(item.pattern)}</h3>
              <p><b>Влияние:</b> {escape(item.business_impact)}</p>
              <p><b>Действие:</b> {escape(item.action)}</p>
              <p><b>Метрика:</b> {escape(item.target_metric)}</p>
              <small>Основание: {escape(', '.join(item.visit_ids))}</small>
            </div>
            """,
            unsafe_allow_html=True,
        )

    confirmed = sum(value == "confirmed" for value in decisions.values())
    dismissed = sum(value == "dismissed" for value in decisions.values())
    c1, c2, c3 = st.columns(3)
    c1.metric("Подтверждено", confirmed)
    c2.metric("Снято руководителем", dismissed)
    c3.metric("В плане", len(summary.next_shift_plan))

    if summary.manager_gap_matrix:
        st.markdown("### Матрица точек роста по менеджерам")
        rows = []
        for manager, gaps in summary.manager_gap_matrix.items():
            row = {"Менеджер": manager}
            row.update({STEP_NAMES.get(step, step): count for step, count in gaps.items()})
            rows.append(row)
        st.dataframe(pd.DataFrame(rows).fillna(0), use_container_width=True, hide_index=True)


def built_in_scope_picker() -> AnalysisScope | None:
    shifts = [load_shift(path) for path in list_shift_paths()]
    if not shifts:
        return None
    by_id = {shift.shift_id: shift for shift in shifts}
    demo_id = "kukuevo-2026-06-11"
    default_id = demo_id if demo_id in by_id else shifts[0].shift_id
    mode = st.segmented_control(
        "Объём анализа",
        ["Одна смена", "Несколько", "Период"],
        default="Одна смена",
    )

    selected: list[Shift]
    if mode == "Одна смена":
        ids = list(by_id)
        selected_id = st.selectbox(
            "Смена",
            options=ids,
            index=ids.index(default_id),
            format_func=lambda value: format_shift(by_id[value]),
        )
        selected = [by_id[selected_id]]
    elif mode == "Несколько":
        selected_ids = st.multiselect(
            "Смены",
            options=list(by_id),
            default=[default_id],
            format_func=lambda value: format_shift(by_id[value]),
        )
        selected = [by_id[value] for value in selected_ids]
    else:
        dated = [shift for shift in shifts if shift_date(shift)]
        minimum = min(shift_date(shift) for shift in dated)
        maximum = max(shift_date(shift) for shift in dated)
        default_date = shift_date(by_id[default_id]) or minimum
        period = st.date_input(
            "Период",
            value=(default_date, default_date),
            min_value=minimum,
            max_value=maximum,
            format="DD.MM.YYYY",
        )
        if isinstance(period, tuple) and len(period) == 2:
            start, end = period
        elif isinstance(period, date):
            start = end = period
        else:
            start = end = default_date
        village_options = sorted({shift.village or "Не указано" for shift in shifts})
        villages = st.multiselect("СНТ", village_options, default=village_options)
        manager_options = sorted({shift.manager for shift in shifts})
        managers = st.multiselect("Менеджеры", manager_options, default=manager_options)
        selected = select_shifts_for_period(
            shifts,
            start,
            end,
            villages=set(villages),
            managers=set(managers),
        )

    if not selected:
        st.warning("В выборке нет смен.")
        return None
    scope = build_scope(selected)
    saved = sum(load_saved_shift(shift) is not None for shift in selected)
    st.caption(
        f"Выбрано: {len(selected)} смен · {len(scope.visits)} консультаций. "
        f"Сохранённый разбор есть для {saved} смен."
    )
    if len(scope.visits) > 20 and saved < len(selected):
        st.warning("Живой анализ большой выборки может занять несколько минут.")
    return scope


def uploaded_scope_picker() -> AnalysisScope | None:
    files = st.file_uploader(
        "JSON смен или консультаций", type=["json"], accept_multiple_files=True
    )
    if not files:
        return None
    try:
        return build_scope(parse_uploaded_transcript(item) for item in files)
    except Exception as exc:
        st.error(f"Не удалось прочитать JSON: {exc}")
        return None


def audio_scope_picker(force: bool) -> AnalysisScope | None:
    st.caption("Встроенный пример · 55 секунд")
    st.audio(str(ROOT / "demo" / "demo_consultation.wav"))
    if st.button("Открыть разбор демо-аудио", use_container_width=True):
        scope, analyses = load_saved_audio_demo()
        st.session_state["active_scope"] = scope
        st.session_state["analyses"] = analyses
        st.toast("Открыт сохранённый результат SaluteSpeech → GigaChat")

    st.divider()
    manager = st.text_input("Имя менеджера", value="Не указан")
    audio_files = st.file_uploader(
        "Один файл — одна консультация",
        type=["flac", "mp3", "mp4", "mpeg", "mpga", "m4a", "ogg", "wav", "webm"],
        accept_multiple_files=True,
    )
    if audio_files and st.button("Распознать аудио", use_container_width=True):
        visits: list[Visit] = []
        with st.spinner("Распознаём русскую речь…"):
            client = AIStudioClient()
            for uploaded in audio_files:
                suffix = Path(uploaded.name).suffix
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp:
                    temp.write(uploaded.getvalue())
                    temp_path = Path(temp.name)
                try:
                    transcription = transcribe_audio(temp_path)
                    structured_turns = structure_transcription(
                        transcription, client=client, force=force
                    )
                    visits.append(
                        visit_from_transcription(
                            transcription,
                            filename=uploaded.name,
                            manager=manager,
                            structured_turns=structured_turns,
                        )
                    )
                finally:
                    temp_path.unlink(missing_ok=True)
        shift = Shift(
            shift_id="uploaded-audio",
            village="Загруженные аудиозаписи",
            manager=manager,
            visits=visits,
        )
        st.session_state["pending_audio_scope"] = build_scope([shift])
    return st.session_state.get("pending_audio_scope")


with st.sidebar:
    st.markdown("## Новая аналитика")
    source = st.radio(
        "Источник", ["Встроенные смены", "Расшифровки JSON", "Аудиозаписи"]
    )
    force = st.checkbox(
        "Перезапустить без кеша",
        value=False,
        help="Игнорирует сохранённые результаты и выполняет новые запросы к AI Studio.",
    )
    if source == "Встроенные смены":
        selected_scope = built_in_scope_picker()
    elif source == "Расшифровки JSON":
        selected_scope = uploaded_scope_picker()
    else:
        selected_scope = audio_scope_picker(force)

    run = st.button(
        "Открыть аналитику" if selected_scope else "Выберите данные",
        type="primary",
        use_container_width=True,
        disabled=selected_scope is None,
    )


if run and selected_scope is not None:
    try:
        analyses = resolve_scope(selected_scope, force=force)
        st.session_state["active_scope"] = selected_scope
        st.session_state["analyses"] = analyses
        st.toast(f"Готово: {len(analyses)} консультаций")
    except AIStudioError as exc:
        st.error(str(exc))
    except Exception as exc:
        st.exception(exc)


if "active_scope" not in st.session_state:
    default_shift = load_shift(ROOT / "data" / "shifts" / "kukuevo-2026-06-11.json")
    saved = load_saved_shift(default_shift)
    if saved:
        st.session_state["active_scope"] = build_scope([default_shift])
        st.session_state["analyses"] = saved


if "active_scope" in st.session_state and "analyses" in st.session_state:
    active_scope: AnalysisScope = st.session_state["active_scope"]
    active_analyses: list[VisitAnalysis] = st.session_state["analyses"]
    page = render_scope_header(active_scope, active_analyses)
    if page == "Обзор":
        render_overview(active_scope, active_analyses)
    elif page == "Консультации":
        render_consultations(active_scope, active_analyses)
    elif page == "План действий":
        render_plan(active_scope, active_analyses)
    else:
        render_learning(active_scope, active_analyses, STEP_NAMES, OUTCOME_NAMES)
else:
    st.markdown(
        '<div class="signal-brand"><span class="signal-logo">⌁</span>'
        "<strong>SkyNet Signal</strong></div>",
        unsafe_allow_html=True,
    )
    st.info("Выберите одну смену, несколько смен или период в боковой панели.")
