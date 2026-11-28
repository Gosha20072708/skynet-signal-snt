# -*- coding: utf-8 -*-
"""Метрики аудиослоя: правильно ли запись нарезана на разговоры.

Сравнивает выход audio/pipeline.py с картой сегментов, которую пишет
tools/make_fake_recording.py (а для настоящих mp3 — с размеченной вручную
картой того же формата).

Что считаем:
  найдено      сколько настоящих разговоров конвейер нашёл (перекрытие ≥ 50%)
  слиплось     сколько настоящих разговоров попало в один кусок
  лишние       куски, которые конвейер счёл разговором, а это шум или радио
  отброшено    что он сам отбросил и правильно ли
  голоса       совпало ли число говорящих в найденном разговоре

Запуск:
    python eval/run_eval_audio.py --pred out/asr/kukuevo-2026-06-08.json \\
        --map audio/fake/kukuevo-2026-06-08.map.json
"""

import argparse
import json
from pathlib import Path


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True, help="выход audio/pipeline.py")
    ap.add_argument("--map", required=True, help="карта сегментов записи")
    ap.add_argument("--shift", default=None, help="data/shifts/<id>.json для числа говорящих")
    args = ap.parse_args()

    pred = json.loads(Path(args.pred).read_text(encoding="utf-8"))
    ref = json.loads(Path(args.map).read_text(encoding="utf-8"))

    true_visits = [s for s in ref["segments"] if s["kind"] == "visit"]
    not_visits = [s for s in ref["segments"] if s["kind"] in ("noise", "manager_phone",
                                                              "staff_talk")]
    found = pred["visits"]

    speakers_true = {}
    if args.shift:
        shift = json.loads(Path(args.shift).read_text(encoding="utf-8"))
        speakers_true = {v["visit_id"]: len(v["speakers"]) for v in shift["visits"]}

    hit, merged, speaker_ok, speaker_checked = 0, 0, 0, 0
    report = []
    for t in true_visits:
        dur = t["t_end"] - t["t_start"]
        best, best_ov = None, 0.0
        for p in found:
            ov = overlap(t["t_start"], t["t_end"], p["t_start"], p["t_end"])
            if ov > best_ov:
                best, best_ov = p, ov
        if best is not None and best_ov >= 0.5 * dur:
            hit += 1
            # в один найденный кусок попало несколько настоящих разговоров
            inside = sum(1 for o in true_visits
                         if overlap(o["t_start"], o["t_end"],
                                    best["t_start"], best["t_end"]) >= 0.5 * (o["t_end"] - o["t_start"]))
            if inside > 1:
                merged += 1
            if t["visit_id"] in speakers_true:
                speaker_checked += 1
                if len(best["speakers"]) == speakers_true[t["visit_id"]]:
                    speaker_ok += 1
            report.append((t["visit_id"], "найден", round(best_ov / dur * 100), inside))
        else:
            report.append((t["visit_id"], "потерян", round(best_ov / dur * 100) if best else 0, 0))

    # лишние: найденный разговор, который не перекрывает ни один настоящий
    extra = []
    for p in found:
        if not any(overlap(t["t_start"], t["t_end"], p["t_start"], p["t_end"]) > 1.0
                   for t in true_visits):
            what = "неизвестно"
            for s in not_visits:
                if overlap(s["t_start"], s["t_end"], p["t_start"], p["t_end"]) > 1.0:
                    what = s["label"]
                    break
            extra.append((p["visit_id"], what))

    # правильно ли отброшены куски, которые разговором не были
    dropped_ok = 0
    for d in pred.get("rejected", []):
        if not any(overlap(t["t_start"], t["t_end"], d["t_start"], d["t_end"]) > 2.0
                   for t in true_visits):
            dropped_ok += 1

    print("разговоров в записи: {n}".format(n=len(true_visits)))
    print("найдено:             {h} ({p:.0f}%)".format(
        h=hit, p=hit / max(len(true_visits), 1) * 100))
    print("слиплось с соседним: {m}".format(m=merged))
    print("лишних разговоров:   {e}".format(e=len(extra)))
    print("отброшено кусков:    {d}, из них правильно {ok}".format(
        d=len(pred.get("rejected", [])), ok=dropped_ok))
    if speaker_checked:
        print("число говорящих угадано: {a} из {b}".format(a=speaker_ok, b=speaker_checked))
    print()
    for vid, status, pct, inside in report:
        print("  {s:8} {v}  перекрытие {p}%{m}".format(
            s=status, v=vid, p=pct, m="  (слиплось с соседним)" if inside > 1 else ""))
    for vid, what in extra:
        print("  лишний   {v}  это {w}".format(v=vid, w=what))


if __name__ == "__main__":
    main()
