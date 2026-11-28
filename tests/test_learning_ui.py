"""Run with RUN_UI_TESTS=1 where local asyncio sockets are available."""
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.getenv("RUN_UI_TESTS") != "1", reason="UI tests require local sockets")


def test_learning_review_workflow(tmp_path):
    from streamlit.testing.v1 import AppTest
    script = '''
import streamlit as st
from pathlib import Path
import core.coaching as coaching
import core.decisions as decisions
from core.models import Shift, Visit, VisitAnalysis
from core.period import build_scope
from datetime import date
from app.learning_views import render_learning
coaching.ROOT = decisions.ROOT = Path(DB_ROOT)
if not coaching.load_sessions():
    coaching.save_session(title="Стоимость", step_id="cost_clarity", instruction_date=date(2026,6,11), window_days=2)
shifts=[]; analyses=[]
for vid,day,status,label in [("a","2026-06-10","done","application"),("b","2026-06-11","missed","thinking")]:
    v=Visit(visit_id=vid,shift_id=vid,manager="Анна",turns=[
        {"idx":0,"speaker":"visitor","text":"Хочу подключить интернет на дачу. Сколько стоит роутер? Только летом."},
        {"idx":2,"speaker":"manager","text":"Подключение, оборудование и тариф считаются отдельно."},
        {"idx":5,"speaker":"visitor","text":"Спасибо."}])
    shifts.append(Shift(shift_id=vid,date=day,village="СНТ А",coverage="full",visits=[v]))
    analyses.append(VisitAnalysis(visit_id=vid,outcome={"label":label,"evidence":[5]},checklist=[
        {"step_id":"cost_clarity","status":status,"evidence":[2] if status=="done" else [],"comment":"Учебная оценка"}]))
render_learning(build_scope(shifts),analyses,{"cost_clarity":"Прозрачная стоимость"},{"application":"Заявка","thinking":"Думает"})
'''.replace("DB_ROOT", repr(str(tmp_path)))
    app = AppTest.from_string(script).run(timeout=20)
    assert not app.exception
    assert any(s.label == "Пара для обучения" for s in app.selectbox)
    next(b for b in app.button if b.label == "Оценка верна").click().run(timeout=20)
    assert not app.exception
    next(s for s in app.selectbox if s.label == "Консультация для проверки").select("b").run(timeout=20)
    next(b for b in app.button if b.label == "Оценка верна").click().run(timeout=20)
    assert not app.exception
    table = next(d.value for d in app.dataframe if "Подтверждено оценок" in d.value.columns)
    assert list(table["Подтверждено оценок"]) == [1, 1]
    assert list(table["Требует доработки · проверенные"]) == ["0.0%", "100.0%"]
    next(b for b in app.button if b.label == "Оспорить оценку").click().run(timeout=20)
    table = next(d.value for d in app.dataframe if "Подтверждено оценок" in d.value.columns)
    assert list(table["Подтверждено оценок"]) == [1, 0]
    assert list(table["Оспорено"]) == [0, 1]
    assert list(table["Требует доработки · проверенные"])[1] == "Нет данных"
    # Another app session reads the same persisted reviews, not its predecessor's memory.
    reopened = AppTest.from_string(script).run(timeout=20)
    assert not reopened.exception
    table = next(d.value for d in reopened.dataframe if "Подтверждено оценок" in d.value.columns)
    assert list(table["Оспорено"]) == [0, 1]


def test_main_application_opens_offline(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    root = Path(__file__).resolve().parents[1]
    app = AppTest.from_file(str(root / "app/streamlit_app.py")).run(timeout=20)
    assert not app.exception
    assert any(r.label == "Источник" for r in app.radio)
