# -*- coding: utf-8 -*-
"""Проверяет, что код агента не заглядывает в правильные ответы.

Правило из AGENTS.md: разбор визита строится только по data/shifts,
config/script.yaml и data/catalog. Разметку и файл ответов открывает
единственный файл — eval/run_eval.py, и только после того, как разбор
уже записан на диск.

Запуск: python tools/check_isolation.py
Код возврата 1, если правило нарушено.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Где ищем нарушения: всё, что участвует в построении разбора.
WATCHED_DIRS = ["core", "llm", "app", "audio", "prompts", "schemas"]

# Кому читать разметку разрешено.
ALLOWED = {"eval/run_eval.py", "eval/run_eval_audio.py",
           "tools/make_answers.py", "tools/check_isolation.py",
           "tools/generate_dataset.py", "tools/make_asr_variant.py",
           "tools/make_fake_recording.py"}

FORBIDDEN = [
    (re.compile(r"ground_truth"), "обращение к разметке data/ground_truth"),
    (re.compile(r"answers\.md"), "обращение к файлу ответов eval/answers.md"),
    (re.compile(r"\.map\.json"), "обращение к карте сегментов записи (ответы аудиослоя)"),
    (re.compile(r"expected_steps|expected_outcome|planted_errors"),
     "поле из разметки (expected_steps / expected_outcome / planted_errors)"),
]

SUFFIXES = {".py", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".ipynb"}


def files_to_check():
    for name in WATCHED_DIRS:
        base = ROOT / name
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in SUFFIXES:
                if "__pycache__" in path.parts:
                    continue
                # сгенерированные записи и их карты — не код агента
                if {"fake", "raw"} & set(path.parts):
                    continue
                yield path


def main():
    violations = []
    for path in files_to_check():
        rel = path.relative_to(ROOT).as_posix()
        if rel in ALLOWED:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for num, line in enumerate(text.splitlines(), 1):
            for pattern, why in FORBIDDEN:
                if pattern.search(line):
                    violations.append((rel, num, why, line.strip()[:90]))

    if not violations:
        checked = sum(1 for _ in files_to_check())
        if checked == 0:
            print("Кода агента пока нет — проверять нечего.")
        else:
            print("Изоляция соблюдена: проверено файлов %d, нарушений нет." % checked)
        return 0

    print("Нарушено правило изоляции (AGENTS.md): код агента видит правильные ответы.\n")
    for rel, num, why, line in violations:
        print("  %s:%d — %s" % (rel, num, why))
        print("      %s" % line)
    print("\nРазбор визита строится только по data/shifts, config/script.yaml")
    print("и data/catalog. Разметку открывает только eval/run_eval.py.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
