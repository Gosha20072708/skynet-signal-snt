# -*- coding: utf-8 -*-
"""Ядро должно переваривать датасет целиком.

Эти тесты ловят ровно тот класс поломок, из-за которого после перегенерации
датасета 21 смена из 30 перестала грузиться: в датасет добавили говорящего,
итог или шаг скрипта, а в модели и словари имён — нет.
"""

from __future__ import annotations

import json
import typing
from pathlib import Path

import pytest

from core.aggregate import STEP_NAMES, aggregate_shift
from core.data import load_script
from core.models import (
    ChecklistItem,
    OutcomeLabel,
    Outcome,
    Shift,
    VisitAnalysis,
)

ROOT = Path(__file__).resolve().parents[1]
SHIFT_FILES = sorted((ROOT / "data" / "shifts").glob("*.json"))
ASR_FILES = sorted((ROOT / "data" / "shifts_asr").glob("*.json"))


def test_dataset_is_present() -> None:
    assert SHIFT_FILES, "нет data/shifts — сначала python tools/generate_dataset.py"


@pytest.mark.parametrize("path", SHIFT_FILES + ASR_FILES, ids=lambda p: p.stem)
def test_every_shift_loads(path: Path) -> None:
    """Включая визиты с третьим голосом и ложные визиты из расшифровки."""
    Shift.model_validate(json.loads(path.read_text(encoding="utf-8")))


def test_every_expected_outcome_is_in_the_schema() -> None:
    allowed = set(typing.get_args(OutcomeLabel))
    found = set()
    for path in (ROOT / "data" / "ground_truth").glob("*.json"):
        for card in json.loads(path.read_text(encoding="utf-8"))["cards"]:
            found.add(card["expected_outcome"])
    missing = sorted(found - allowed)
    assert not missing, (
        "в разметке есть итоги, которых нет в OutcomeLabel: %s. "
        "Модель не сможет вернуть правильный ответ, а схема отклонит его "
        "три раза подряд" % missing
    )


def test_every_script_stage_has_a_human_name() -> None:
    stages = {stage["id"] for stage in load_script()["stages"]}
    missing = sorted(stages - set(STEP_NAMES))
    assert not missing, (
        "шаги скрипта без названия в STEP_NAMES: %s — в интерфейсе покажется "
        "голый идентификатор" % missing
    )


def _analysis(visit_id: str, label: str) -> VisitAnalysis:
    return VisitAnalysis(
        visit_id=visit_id,
        outcome=Outcome(label=label, evidence=[0]),
        checklist=[ChecklistItem(step_id="greeting", status="done", evidence=[0])],
    )


def test_chatters_do_not_dilute_conversion() -> None:
    """Зашедший поговорить про клубнику не мог оформить заявку.

    Если считать его в знаменателе, работа менеджера выглядит тем хуже, чем
    больше болтунов зашло в смену, — а их в датасете треть потока.
    """
    business = [
        _analysis("a", "ticket"),
        _analysis("b", "ticket"),
        _analysis("c", "thinking"),
        _analysis("d", "churn_risk"),
    ]
    chatters = [_analysis("e", "no_business"), _analysis("f", "no_business")]

    assert aggregate_shift("s", business).conversion_percent == 50
    assert aggregate_shift("s", business + chatters).conversion_percent == 50


def test_offtopic_visit_is_not_high_risk() -> None:
    assert _analysis("e", "no_business").risk_level == "low"
    assert _analysis("f", "not_a_visit").risk_level == "low"


def test_interface_has_a_name_for_every_outcome() -> None:
    """Названия итогов в интерфейсе читаем из файла, не импортируя Streamlit.

    Иначе новый итог в схеме уронит экран смены на KeyError — а узнаем мы об этом
    на демо.
    """
    import ast

    source = (ROOT / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "OUTCOME_NAMES" for t in node.targets
        ):
            names = {key.value for key in node.value.keys}
    assert names, "в app/streamlit_app.py не нашёлся словарь OUTCOME_NAMES"
    missing = sorted(set(typing.get_args(OutcomeLabel)) - names)
    assert not missing, "итоги без названия в интерфейсе: %s" % missing
