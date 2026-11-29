# -*- coding: utf-8 -*-
"""Собирает данные для панели руководителя из настоящих разборов.

Панель в web/ сделана на выдуманных кейсах: в её генераторе прямо написано
«never include project inputs». Для защиты это не годится — жюри должно видеть
тот датасет, который мы собрали, и тот вывод, который дала модель.

Скрипт склеивает data/shifts (что было сказано) с out/ (что сказал агент) и
считает срезы, которые и есть продукт: корзины визитов, разрез по посёлкам,
по дням недели, по менеджерам.

Запуск: python tools/export_site_data.py
Результат: site/data/dataset.js (window.SIGNAL_DATA) и site/data/dataset.json.
Файл именно js, потому что страницу открывают двойным щелчком, а локальный
fetch браузер запрещает.
"""

from __future__ import annotations

import datetime
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.aggregate import REASON_NAMES, STEP_NAMES          # noqa: E402
from core.data import load_script                            # noqa: E402

GAP = {"missed", "partial"}
OUT = ROOT / "site" / "data"

BUCKETS = [
    ("sold", "Оформлена заявка", "Человек подключается"),
    ("handled", "Обращение отработано", "Заявка оформлена, срок назван"),
    ("clean", "Без замечаний", "Весь применимый сценарий пройден"),
    ("undersold", "Не дожали", "Ушёл думать, контакт есть, решения нет"),
    ("failed", "Обращение потеряно", "Заявки нет или по ней некуда ехать"),
    ("oversold", "Навязали лишнее", "Продавали тому, кто не просил"),
    ("noise", "Не по делу", "Зашли поговорить"),
]
BUCKET_LABEL = {k: n for k, n, _ in BUCKETS}

MOOD_LABELS = {
    "calm": "спокоен", "chatty": "разговорчив", "anxious": "встревожен",
    "frustrated": "раздражён", "angry": "зол", "satisfied": "доволен",
    "grateful": "благодарен", "resigned": "махнул рукой",
}
TREND_LABELS = {"improved": "ушёл лучше", "stable": "без изменений",
                "worsened": "ушёл хуже"}
SPEAKERS = {"manager": "Менеджер", "visitor": "Посетитель",
            "companion": "Пришёл вместе", "bystander": "Голос из очереди"}
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]
WEEK = ["понедельник", "вторник", "среда", "четверг", "пятница",
        "суббота", "воскресенье"]


def bucket_of(analysis: dict) -> str:
    steps = {i["step_id"]: i["status"] for i in analysis["checklist"]}
    gaps = [k for k, v in steps.items() if v in GAP]
    outcome = analysis["outcome"]["label"]
    over = analysis.get("overreach")
    if outcome in ("no_business", "not_a_visit"):
        return "oversold" if over else "noise"
    if over and over.get("kind") == "upsell_unasked":
        return "oversold"
    if steps.get("ticket") == "missed":
        return "failed"
    if outcome == "application":
        return "undersold" if "subscription" in gaps else "sold"
    if outcome in ("thinking", "promised_callback", "rejected"):
        return "undersold"
    return "clean" if not gaps else "handled"


def ru_date(iso: str) -> str:
    d = datetime.date.fromisoformat(iso)
    return "%d %s" % (d.day, MONTHS[d.month - 1])


def metrics(rows: list[dict]) -> dict:
    """Срез: сколько визитов, что продали, что потеряли, где просели шаги."""
    analyzed = [r for r in rows if r["analyzed"]]
    counts = Counter(r["bucket"] for r in analyzed)
    business = [r for r in analyzed if r["bucket"] not in ("noise",)]
    gaps = Counter()
    for r in analyzed:
        for g in r["gaps"]:
            gaps[g["step_id"]] += 1
    moods = Counter(r["mood"]["trend"] for r in analyzed if r.get("mood"))
    return {
        "visits": len(rows),
        "analyzed": len(analyzed),
        "buckets": [{"key": k, "label": n, "count": counts.get(k, 0)}
                    for k, n, _ in BUCKETS],
        "sold": counts.get("sold", 0),
        "failed": counts.get("failed", 0),
        "conversion": round(100 * counts.get("sold", 0) / len(business)) if business else 0,
        "loss_rate": round(100 * counts.get("failed", 0) / len(business)) if business else 0,
        "avg_gaps": round(sum(len(r["gaps"]) for r in analyzed) / len(analyzed), 1)
        if analyzed else 0,
        "mood": {k: moods.get(k, 0) for k in ("improved", "stable", "worsened")},
        "top_gaps": [{"step_id": s, "name": STEP_NAMES.get(s, s), "count": c}
                     for s, c in gaps.most_common(6)],
    }


def main() -> None:
    script = load_script()
    outcomes = script["outcomes"]
    visit_types = script["visit_types"]

    analyses: dict[str, dict] = {}
    for path in sorted((ROOT / "out").glob("*.json")):
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            print("пропускаю битый файл:", path.name)
            continue
        for item in result.get("analyses", []):
            analyses[item["visit_id"]] = item

    rows: list[dict] = []
    for path in sorted((ROOT / "data" / "shifts").glob("*.json")):
        shift = json.loads(path.read_text(encoding="utf-8"))
        day = datetime.date.fromisoformat(shift["date"])
        for visit in shift["visits"]:
            a = analyses.get(visit["visit_id"])
            row = {
                "visit_id": visit["visit_id"],
                "shift_id": shift["shift_id"],
                "village": shift["village"],
                "coverage": shift["coverage"],
                "date": shift["date"],
                "date_label": ru_date(shift["date"]),
                "weekday": day.weekday(),
                "weekday_label": WEEK[day.weekday()],
                "started_at": visit.get("started_at", ""),
                "manager": visit["manager"],
                "speakers": visit.get("speakers", []),
                "turns": [{"idx": t["idx"], "speaker": t["speaker"],
                           "role": SPEAKERS.get(t["speaker"], t["speaker"]),
                           "text": t["text"]} for t in visit["turns"]],
                "analyzed": a is not None,
            }
            if a:
                steps = {i["step_id"]: i for i in a["checklist"]}
                row.update({
                    "visit_type": a.get("visit_type"),
                    "visit_type_label": visit_types.get(a.get("visit_type"), ""),
                    "confidence": a.get("visit_type_confidence"),
                    "outcome": a["outcome"]["label"],
                    "outcome_label": outcomes.get(a["outcome"]["label"], a["outcome"]["label"]),
                    "outcome_evidence": a["outcome"].get("evidence", []),
                    "bucket": bucket_of(a),
                    "gaps": [{"step_id": k, "name": STEP_NAMES.get(k, k),
                              "status": v["status"], "comment": v.get("comment", ""),
                              "evidence": v.get("evidence", [])}
                             for k, v in steps.items() if v["status"] in GAP],
                    "done_steps": sum(1 for v in steps.values() if v["status"] == "done"),
                    "refusal_reasons": [{"code": r["code"],
                                         "label": REASON_NAMES.get(r["code"], r["code"]),
                                         "evidence": r.get("evidence", [])}
                                        for r in a.get("refusal_reasons", [])],
                    "break_point": a.get("break_point"),
                    "facts": a.get("facts", []),
                    "overreach": a.get("overreach"),
                    "mood": a.get("mood"),
                    "mood_label": (
                        "%s → %s" % (MOOD_LABELS.get(a["mood"]["at_start"], ""),
                                     MOOD_LABELS.get(a["mood"]["at_end"], ""))
                        if a.get("mood") else ""),
                })
            else:
                row.update({"visit_type": None, "outcome": None, "bucket": None,
                            "gaps": [], "facts": [], "mood": None})
            rows.append(row)

    by_day = defaultdict(list)
    by_village = defaultdict(list)
    by_manager = defaultdict(list)
    by_weekday = defaultdict(list)
    by_month = defaultdict(list)
    for r in rows:
        by_day[r["date"]].append(r)
        by_village[r["village"]].append(r)
        by_manager[r["manager"]].append(r)
        by_weekday[r["weekday"]].append(r)
        by_month[r["date"][:7]].append(r)

    def week_key(iso: str) -> str:
        y, w, _ = datetime.date.fromisoformat(iso).isocalendar()
        return "%d-W%02d" % (y, w)

    by_week = defaultdict(list)
    for r in rows:
        by_week[week_key(r["date"])].append(r)

    def period(mapping, label):
        return [{"key": k, "label": label(k, v), "metrics": metrics(v),
                 "visit_ids": [r["visit_id"] for r in v]}
                for k, v in sorted(mapping.items())]

    def week_label(key, group):
        days = sorted({r["date"] for r in group})
        return "%s — %s" % (ru_date(days[0]), ru_date(days[-1]))

    data = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "source": "настоящие разборы из out/, данные из data/shifts",
        "totals": metrics(rows),
        "buckets_meta": [{"key": k, "label": n, "hint": h} for k, n, h in BUCKETS],
        "trend_labels": TREND_LABELS,
        "periods": {
            "day": period(by_day, lambda k, v: ru_date(k)),
            "week": period(by_week, week_label),
            "month": period(by_month, lambda k, v: "%s %s" % (
                MONTHS[int(k[5:]) - 1].capitalize().replace("я", "ь")
                if False else MONTHS[int(k[5:]) - 1], k[:4])),
        },
        "villages": [{"name": k, "metrics": metrics(v)} for k, v in sorted(by_village.items())],
        "managers": [{"name": k, "metrics": metrics(v)} for k, v in sorted(by_manager.items())],
        "weekdays": [{"key": k, "label": WEEK[k], "metrics": metrics(by_weekday[k])}
                     for k in sorted(by_weekday)],
        "visits": rows,
    }

    OUT.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / "dataset.json").write_text(text, encoding="utf-8")
    (OUT / "dataset.js").write_text("window.SIGNAL_DATA = " + text + ";\n",
                                    encoding="utf-8")
    print("визитов %d, разобрано %d, дней %d, недель %d" % (
        len(rows), data["totals"]["analyzed"], len(by_day), len(by_week)))
    print("%.0f КБ -> %s" % (len(text) / 1024, OUT / "dataset.js"))


if __name__ == "__main__":
    main()
