# -*- coding: utf-8 -*-
"""Проверяет, что актуальная документация не отстала от проекта.

Запуск из корня:
    python tools/check_docs.py

Проверка намеренно охватывает только канонические документы. Исторические
design/memory могут содержать старые числа, но обязаны быть явно помечены как
исторические в индексе документации.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CURRENT_DOCS = [
    ROOT / "README.md",
    ROOT / "PROJECT_STATE.md",
    ROOT / "AGENTS.md",
    ROOT / "docs" / "README.md",
    ROOT / "docs" / "quickstart.md",
    ROOT / "docs" / "architecture.md",
    ROOT / "docs" / "development.md",
    ROOT / "docs" / "git-workflow.md",
    ROOT / "data" / "README.md",
]
REQUIRED = CURRENT_DOCS + [
    ROOT / "data" / "index.json",
    ROOT / ".github" / "workflows" / "docs-consistency.yml",
]
LINK_RE = re.compile(r"(?<!!)\[[^]]+\]\(([^)]+)\)")


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def check_links(path: Path, text: str, errors: list[str]) -> None:
    for raw in LINK_RE.findall(text):
        target = raw.strip().split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        target = target.split(" ", 1)[0]
        resolved = (path.parent / target).resolve()
        try:
            resolved.relative_to(ROOT.resolve())
        except ValueError:
            fail(errors, f"{path.relative_to(ROOT)}: ссылка выходит за репозиторий: {raw}")
            continue
        if not resolved.exists():
            fail(errors, f"{path.relative_to(ROOT)}: не найдена ссылка {raw}")


def main() -> int:
    errors: list[str] = []
    for path in REQUIRED:
        if not path.exists():
            fail(errors, f"нет обязательного файла: {path.relative_to(ROOT)}")

    if errors:
        print("\n".join(f"ERROR: {item}" for item in errors))
        return 1

    index = json.loads((ROOT / "data" / "index.json").read_text(encoding="utf-8"))
    visits = index["stats"]["visits"]
    shifts = len(index["shifts"])
    turns = index["stats"]["turns"]

    texts = {path: path.read_text(encoding="utf-8") for path in CURRENT_DOCS}
    for path, text in texts.items():
        check_links(path, text, errors)

    for path in (ROOT / "README.md", ROOT / "PROJECT_STATE.md", ROOT / "data" / "README.md"):
        text = texts[path]
        for value, label in ((visits, "консультаций"), (shifts, "смен")):
            if str(value) not in text:
                fail(errors, f"{path.relative_to(ROOT)}: нет актуального числа {label}: {value}")

    state = texts[ROOT / "PROJECT_STATE.md"]
    for token in (str(visits), str(shifts), f"{turns:,}".replace(",", " ")):
        if token not in state:
            fail(errors, f"PROJECT_STATE.md: нет значения {token} из data/index.json")

    agents = texts[ROOT / "AGENTS.md"]
    for heading in (
        "Порядок входа в проект",
        "Definition of Done",
        "Матрица обязательного обновления документации",
        "Перед завершением контекста",
    ):
        if heading not in agents:
            fail(errors, f"AGENTS.md: отсутствует раздел «{heading}»")

    forbidden = {
        "README.md": ("ядро агента — нет", "ядро агента: разбор визита, сводка смены | в работе"),
        "AGENTS.md": ("ядро агента — нет", "## Что делать дальше"),
        "PROJECT_STATE.md": ("ядро агента — нет",),
    }
    for name, phrases in forbidden.items():
        text = texts[ROOT / name].lower()
        for phrase in phrases:
            if phrase.lower() in text:
                fail(errors, f"{name}: устаревшая формулировка «{phrase}»")

    stale_patterns = (
        re.compile(r"\b139\s+(?:разговор|консультац)", re.IGNORECASE),
        re.compile(r"\b98\s+(?:визит|разговор|консультац)", re.IGNORECASE),
        re.compile(r"3\s+пос[её]лка\s*[×x]\s*10\s+дн", re.IGNORECASE),
    )
    for path, text in texts.items():
        for pattern in stale_patterns:
            if pattern.search(text):
                fail(errors, f"{path.relative_to(ROOT)}: найдено устаревшее число")

    if errors:
        print("Проверка документации не пройдена:\n")
        print("\n".join(f"- {item}" for item in errors))
        return 1

    print(
        "Документация согласована: "
        f"{visits} консультаций, {shifts} смен, {turns} реплик; ссылки корректны."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
