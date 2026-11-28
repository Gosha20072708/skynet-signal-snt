from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from audio.transcribe import transcribe_audio, visit_from_transcription
from audio.structure import structure_transcription
from core.aggregate import REASON_NAMES, STEP_NAMES, aggregate_shift
from core.analyze_visit import analyze_visit
from core.data import list_shift_paths, load_catalog, load_script, load_shift
from core.models import Shift, Visit, VisitAnalysis
from llm.client import AIStudioClient, AIStudioError


OUTCOME_NAMES = {
    "application": "Заявка",
    "ticket": "Обращение зарегистрировано",
    "resolved_onsite": "Решено на месте",
    "promised_callback": "Обещан обратный звонок",
    "thinking": "Клиент думает",
    "rejected": "Отказ",
    "churn_risk": "Риск ухода",
}
RISK_NAMES = {"low": "Низкий", "medium": "Средний", "high": "Высокий"}
STATUS_NAMES = {
    "done": "Выполнено",
    "partial": "Частично",
    "missed": "Пропущено",
    "not_applicable": "Не применимо",
    "unknown": "Недостаточно данных",
}


st.set_page_config(
    page_title="SkyNet Signal",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(
    """
    <style>
    .block-container {padding-top: 1.4rem; padding-bottom: 3rem;}
    [data-testid="stMetric"] {background: #f6f8fb; border: 1px solid #e3e8ef;
        padding: 14px; border-radius: 14px;}
    [data-testid="stMetric"] * {color: #182230 !important;}
    .signal-card {border: 1px solid #e3e8ef; border-left: 5px solid #6c63ff;
        border-radius: 12px; padding: 16px 18px; margin: 10px 0;
        background: white; color: #182230;}
    .signal-kicker {color: #6c63ff; font-weight: 700; font-size: .82rem;
        text-transform: uppercase; letter-spacing: .04em;}
    .muted {color: #667085;}
    </style>
    """,
    unsafe_allow_html=True,
)


def analyze_visits(visits: list[Visit], *, force: bool = False) -> list[VisitAnalysis]:
    client = AIStudioClient()
    script = load_script()
    catalog = load_catalog()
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


def load_saved_demo(shift: Shift) -> list[VisitAnalysis] | None:
    path = ROOT / "out" / f"{shift.shift_id}.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    analyses = [VisitAnalysis.model_validate(item) for item in payload["analyses"]]
    expected_ids = [visit.visit_id for visit in shift.visits]
    if [item.visit_id for item in analyses] != expected_ids:
        return None
    return analyses


def parse_uploaded_transcript(uploaded) -> Shift:
    payload = json.loads(uploaded.getvalue().decode("utf-8-sig"))
    if "visits" in payload:
        return Shift.model_validate(payload)
    visit = Visit.model_validate(payload)
    return Shift(
        shift_id=visit.shift_id,
        manager=visit.manager,
        visits=[visit],
    )


def load_saved_audio_demo() -> tuple[Shift, list[VisitAnalysis]]:
    payload = json.loads(
        (ROOT / "demo" / "demo_consultation_analysis.json").read_text(
            encoding="utf-8"
        )
    )
    visit = Visit.model_validate(payload["visit"])
    analysis = VisitAnalysis.model_validate(payload["analysis"])
    shift = Shift(
        shift_id="demo-audio",
        village="Демонстрационная аудиозапись",
        manager=visit.manager,
        visits=[visit],
    )
    return shift, [analysis]


def render_transcript(visit: Visit, evidence: set[int]) -> None:
    for turn in visit.turns:
        speaker = {
            "manager": "Менеджер",
            "visitor": "Посетитель",
            "unknown": "Речь",
        }[turn.speaker]
        prefix = "🔎 " if turn.idx in evidence else ""
        if turn.idx in evidence:
            st.markdown(
                f"**{prefix}{turn.idx}. {speaker}:** :orange[{turn.text}]"
            )
        else:
            st.markdown(f"**{turn.idx}. {speaker}:** {turn.text}")


def render_results(shift: Shift, analyses: list[VisitAnalysis]) -> None:
    summary = aggregate_shift(
        shift.shift_id,
        analyses,
        manager_by_visit={visit.visit_id: visit.manager for visit in shift.visits},
    )
    st.divider()
    st.subheader(f"Смена {shift.date or ''} · {shift.village or shift.shift_id}")
    st.caption(f"Менеджер: {shift.manager} · Проанализировано: {len(analyses)}")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Консультаций", summary.total_visits)
    m2.metric("Положительный результат", f"{summary.conversion_percent}%")
    m3.metric("Выполнение сценария", f"{summary.average_script_completion}%")
    m4.metric("Высокий риск", sum(a.risk_level == "high" for a in analyses))

    visit_by_id = {item.visit_id: item for item in shift.visits}
    rows = []
    for index, analysis in enumerate(analyses, start=1):
        visit = visit_by_id[analysis.visit_id]
        gaps = [
            STEP_NAMES.get(item.step_id, item.step_id)
            for item in analysis.checklist
            if item.status in {"missed", "partial"}
        ]
        reasons = [REASON_NAMES.get(item.code, item.code) for item in analysis.refusal_reasons]
        rows.append(
            {
                "Консультация": f"№{index} · {visit.started_at or 'без времени'}",
                "_visit_id": analysis.visit_id,
                "Итог": OUTCOME_NAMES[analysis.outcome.label],
                "Риск": RISK_NAMES[analysis.risk_level],
                "Сценарий": f"{analysis.completion_percent}%",
                "Возражение": reasons[0] if reasons else "—",
                "Точка роста": gaps[0] if gaps else "Критичных нет",
            }
        )
    st.subheader("Консультации")
    visible_rows = [{k: v for k, v in row.items() if k != "_visit_id"} for row in rows]
    st.dataframe(pd.DataFrame(visible_rows), use_container_width=True, hide_index=True)

    analysis_by_id = {item.visit_id: item for item in analyses}
    selected_id = st.selectbox(
        "Открыть подробный разбор",
        options=[item.visit_id for item in analyses],
        format_func=lambda value: next(
            row["Консультация"] + " · " + row["Итог"]
            for row in rows
            if row["_visit_id"] == value
        ),
    )
    selected = analysis_by_id[selected_id]
    visit = visit_by_id[selected_id]
    details, transcript = st.tabs(["Разбор консультации", "Расшифровка и evidence"])
    with details:
        left, right = st.columns([1.1, 1])
        with left:
            st.markdown("#### Чек-лист сценария")
            checklist_rows = [
                {
                    "Этап": STEP_NAMES.get(item.step_id, item.step_id),
                    "Статус": STATUS_NAMES[item.status],
                    "Комментарий": item.comment,
                    "Реплики": ", ".join(map(str, item.evidence)) or "—",
                }
                for item in selected.checklist
            ]
            st.dataframe(
                pd.DataFrame(checklist_rows), use_container_width=True, hide_index=True
            )
        with right:
            st.markdown("#### Почему получился такой итог")
            st.write(OUTCOME_NAMES[selected.outcome.label])
            if selected.break_point:
                st.warning(
                    f"Точка перелома — реплика {selected.break_point.turn_idx}: "
                    f"{selected.break_point.why}"
                )
            for reason in selected.refusal_reasons:
                st.write(f"• {REASON_NAMES.get(reason.code, reason.code)}")
            if selected.good_moves:
                st.markdown("#### Что получилось хорошо")
                for move in selected.good_moves:
                    st.success(move.comment)
            if selected.facts:
                st.markdown("#### Проверка фактов")
                for fact in selected.facts:
                    icon = "✅" if fact.status == "correct" else "⚠️"
                    st.write(f"{icon} {fact.claim}: {fact.expected or fact.status}")
    with transcript:
        evidence = set(selected.outcome.evidence)
        for item in selected.checklist:
            evidence.update(item.evidence)
        for item in selected.refusal_reasons:
            evidence.update(item.evidence)
        render_transcript(visit, evidence)

    st.subheader("Картина смены")
    chart_data = pd.DataFrame(
        {
            "Этап": [STEP_NAMES.get(item.step_id, item.step_id) for item in summary.step_gaps],
            "Количество консультаций": [item.count for item in summary.step_gaps],
        }
    )
    if not chart_data.empty:
        st.bar_chart(chart_data.set_index("Этап"))
    else:
        st.success("Повторяющихся пропусков сценария не найдено.")

    if summary.manager_gap_matrix:
        st.markdown("#### Матрица точек роста по менеджерам")
        manager_rows = []
        for manager, gaps in summary.manager_gap_matrix.items():
            row = {"Менеджер": manager}
            row.update({STEP_NAMES.get(step, step): count for step, count in gaps.items()})
            manager_rows.append(row)
        st.dataframe(
            pd.DataFrame(manager_rows).fillna(0),
            use_container_width=True,
            hide_index=True,
        )

    st.subheader("План следующей смены")
    for item in summary.next_shift_plan:
        st.markdown(
            f"""
            <div class="signal-card">
              <div class="signal-kicker">Приоритет {item.priority}</div>
              <h4>{item.pattern}</h4>
              <p><b>Влияние:</b> {item.business_impact}</p>
              <p><b>Действие:</b> {item.action}</p>
              <p><b>Метрика:</b> {item.target_metric}</p>
              <p class="muted">Основание: {', '.join(item.visit_ids)}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )


st.title("📡 SkyNet Signal")
st.write("ИИ-агент разбирает очные консультации и превращает их в план роста продаж.")

with st.sidebar:
    st.header("Новая аналитика")
    source = st.radio(
        "Источник",
        ["Демо-смена", "Расшифровка JSON", "Аудиозаписи"],
    )
    force = st.checkbox(
        "Перезапустить анализ без кеша",
        value=False,
        help="Выполняет новые запросы к AI Studio и требует доступ в интернет.",
    )

    selected_shift: Shift | None = None
    if source == "Демо-смена":
        paths = list_shift_paths()
        default_index = next(
            (i for i, path in enumerate(paths) if path.stem == "kukuevo-2026-06-11"),
            0,
        )
        chosen = st.selectbox(
            "Смена",
            paths,
            index=default_index,
            format_func=lambda path: path.stem,
        )
        selected_shift = load_shift(chosen)
    elif source == "Расшифровка JSON":
        transcript_file = st.file_uploader("JSON смены или консультации", type=["json"])
        if transcript_file:
            try:
                selected_shift = parse_uploaded_transcript(transcript_file)
            except Exception as exc:
                st.error(f"Не удалось прочитать JSON: {exc}")
    else:
        st.caption("Встроенный пример · 55 секунд")
        st.audio(str(ROOT / "demo" / "demo_consultation.wav"))
        if st.button("Открыть разбор демо-аудио", use_container_width=True):
            demo_shift, demo_analyses = load_saved_audio_demo()
            st.session_state["active_shift"] = demo_shift
            st.session_state["analyses"] = demo_analyses
            st.toast("Открыт результат SaluteSpeech → GigaChat 4")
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
                for uploaded in audio_files:
                    suffix = Path(uploaded.name).suffix
                    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp:
                        temp.write(uploaded.getvalue())
                        temp_path = Path(temp.name)
                    try:
                        transcription = transcribe_audio(temp_path)
                        client = AIStudioClient()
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
            selected_shift = Shift(
                shift_id="uploaded-audio",
                manager=manager,
                visits=visits,
            )
            st.session_state["pending_shift"] = selected_shift
        selected_shift = st.session_state.get("pending_shift")

    run = st.button(
        "Открыть демо-аналитику" if source == "Демо-смена" and not force else "Запустить анализ",
        type="primary",
        use_container_width=True,
        disabled=selected_shift is None,
    )

if run and selected_shift is not None:
    try:
        st.session_state["active_shift"] = selected_shift
        saved_demo = None if force else load_saved_demo(selected_shift)
        if saved_demo is not None:
            st.session_state["analyses"] = saved_demo
            st.toast("Открыт проверенный демо-результат GigaChat 4")
        else:
            st.session_state["analyses"] = analyze_visits(
                selected_shift.visits, force=force
            )
    except AIStudioError as exc:
        fallback = (
            load_saved_demo(selected_shift) if source == "Демо-смена" else None
        )
        if fallback is not None:
            st.session_state["analyses"] = fallback
            st.warning(
                "Живой запрос к AI Studio недоступен. Открыт сохранённый "
                "проверенный результат демо-смены."
            )
        else:
            st.error(str(exc))
    except Exception as exc:
        st.exception(exc)

if "active_shift" in st.session_state and "analyses" in st.session_state:
    render_results(st.session_state["active_shift"], st.session_state["analyses"])
else:
    st.info(
        "Выберите встроенную смену или загрузите записи. Для презентации рекомендуем "
        "демо-смену kukuevo-2026-06-11."
    )
