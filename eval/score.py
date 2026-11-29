# -*- coding: utf-8 -*-
"""Одна команда, которая говорит, стало лучше или хуже.

Меряем то, что видит руководитель, а не то, что удобно считать:

  итог визита      совпал ли вывод о том, чем кончился разговор
  тип визита       понял ли агент, зачем человек пришёл
  корзина          попал ли визит в ту же категорию смены
                   (продано / отработано / проёбано / не дожали / переизбыток / шум)
  точки роста      замечания агента против заложенных в разметку, причём
                   «пропущен» и «частично» считаются вместе — именно так их
                   показывает интерфейс
  evidence         доля выводов без ссылки на реплику, цель — ноль

Запуск:
    python eval/score.py                 по всем файлам в out/
    python eval/score.py out/a.json ...  по перечисленным
    python eval/score.py --by-village    добавить разрез по посёлкам
"""

from __future__ import annotations

import argparse
import collections
import datetime
import glob
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAP = {"missed", "partial"}


def bucket_from_analysis(analysis: dict) -> str:
    """Корзина по выводу агента. Та же логика, что в генераторе разметки."""
    steps = {item["step_id"]: item["status"] for item in analysis["checklist"]}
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


def load_pairs(paths):
    """Пары «вывод агента — разметка» для всех разобранных визитов."""
    for path in paths:
        result = json.loads(Path(path).read_text(encoding="utf-8"))
        shift_id = result["shift"]["shift_id"]
        truth_path = ROOT / "data" / "ground_truth" / (shift_id + ".json")
        if not truth_path.exists():
            continue
        cards = {c["visit_id"]: c for c in
                 json.loads(truth_path.read_text(encoding="utf-8"))["cards"]}
        for analysis in result["analyses"]:
            card = cards.get(analysis["visit_id"])
            if card:
                yield result["shift"], analysis, card


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--by-village", action="store_true")
    ap.add_argument("--json", action="store_true", help="машиночитаемый вывод")
    args = ap.parse_args()
    paths = args.files or sorted(glob.glob(str(ROOT / "out" / "*.json")))

    n = out_hit = type_hit = type_n = bucket_hit = 0
    tp = fp = fn = 0
    ungrounded = conclusions = 0
    moods = collections.Counter()
    conf = collections.Counter()
    worst_types = collections.Counter()
    worst_buckets = collections.Counter()
    fp_steps = collections.Counter()
    villages = collections.defaultdict(collections.Counter)
    weekdays = collections.defaultdict(lambda: [0, 0])

    for shift, analysis, card in load_pairs(paths):
        n += 1
        out_hit += analysis["outcome"]["label"] == card["expected_outcome"]
        if analysis.get("visit_type"):
            type_n += 1
            if analysis["visit_type"] == card["visit_type"]:
                type_hit += 1
            else:
                worst_types[(card["visit_type"], analysis["visit_type"])] += 1
            conf[analysis.get("visit_type_confidence")] += 1
        if analysis.get("mood"):
            moods[analysis["mood"]["trend"]] += 1

        predicted = {i["step_id"]: i["status"] for i in analysis["checklist"]}
        for step in set(predicted) | set(card["expected_steps"]):
            p = predicted.get(step, "—") in GAP
            t = card["expected_steps"].get(step, {}).get("status", "not_applicable") in GAP
            tp += p and t
            fn += t and not p
            if p and not t:
                fp += 1
                fp_steps[(step, predicted.get(step))] += 1

        for item in analysis["checklist"]:
            if item["status"] in ("done", "partial"):
                conclusions += 1
                ungrounded += not item.get("evidence")
        conclusions += 1
        ungrounded += not analysis["outcome"].get("evidence")

        got = bucket_from_analysis(analysis)
        if got == card["bucket"]:
            bucket_hit += 1
        else:
            worst_buckets[(card["bucket"], got)] += 1
        villages[shift["village"]][got] += 1
        day = datetime.date.fromisoformat(shift["date"]).weekday()
        weekdays[day][0] += 1
        weekdays[day][1] += got == "sold"

    if not n:
        print("нет разобранных визитов")
        return

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    report = {
        "visits": n,
        "outcome": round(100 * out_hit / n),
        "visit_type": round(100 * type_hit / type_n) if type_n else None,
        "bucket": round(100 * bucket_hit / n),
        "gap_precision": round(precision, 2),
        "gap_recall": round(recall, 2),
        "ungrounded": round(100 * ungrounded / conclusions),
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
        return

    print("визитов разобрано: %d" % n)
    print("итог визита     %3d%%" % report["outcome"])
    print("тип визита      %3s%%" % report["visit_type"])
    print("корзина визита  %3d%%" % report["bucket"])
    print("точки роста     точность %.2f, полнота %.2f" % (precision, recall))
    print("без evidence    %3d%%  (цель 0)" % report["ungrounded"])
    print("эмоции          %s" % dict(moods))
    print("уверенность     %s" % {k: v for k, v in conf.items()})

    if worst_types:
        print("\nошибки типа (разметка -> агент):")
        for (t, p), c in worst_types.most_common(5):
            print("  %-22s -> %-22s %d" % (t, p, c))
    if worst_buckets:
        print("\nошибки корзины (разметка -> агент):")
        for (t, p), c in worst_buckets.most_common(6):
            print("  %-10s -> %-10s %d" % (t, p, c))
    if fp_steps:
        print("\nвыдуманные замечания:")
        for (step, status), c in fp_steps.most_common(6):
            print("  %-16s %-8s %d" % (step, status, c))

    if args.by_village:
        order = ["sold", "handled", "clean", "undersold", "failed", "oversold", "noise"]
        print("\n%-18s %s" % ("посёлок", " ".join("%9s" % o for o in order)))
        for name, counts in sorted(villages.items()):
            print("%-18s %s" % (name, " ".join("%9d" % counts[o] for o in order)))
        week = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
        print("\nдни недели (продаж/визитов): " + "  ".join(
            "%s %d/%d" % (week[i], weekdays[i][1], weekdays[i][0]) for i in range(7)))


if __name__ == "__main__":
    main()
