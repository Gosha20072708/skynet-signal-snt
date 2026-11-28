from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def safe_div(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def evaluate(result_path: Path) -> dict:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    shift_id = result["shift"]["shift_id"]
    truth_path = ROOT / "data" / "ground_truth" / f"{shift_id}.json"
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    truth_by_id = {card["visit_id"]: card for card in truth["cards"]}

    outcome_correct = 0
    outcome_total = 0
    tp = fp = fn = 0
    step_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0}
    )
    grounded_items = grounded_total = 0
    conclusion_total = unsupported_conclusions = 0
    insufficient_visits = 0
    visit_turn_counts = {
        visit["visit_id"]: len(visit["turns"]) for visit in result["shift"]["visits"]
    }

    skipped_unknown: list[str] = []
    stale: list[str] = []
    for analysis in result["analyses"]:
        visit_id = analysis["visit_id"]
        expected = truth_by_id.get(visit_id)
        if expected is None:
            # Визита нет в разметке: либо прогон сделан по другой версии датасета,
            # либо это кусок записи, который консультацией не был. Считать по нему
            # нечего, но и падать незачем.
            skipped_unknown.append(visit_id)
            continue
        # Тот же visit_id мог достаться другому разговору после перегенерации
        # датасета. Тогда метрики посчитаются и будут выглядеть правдоподобно,
        # хотя сравнивают разные диалоги. Ловим по числу реплик.
        if expected.get("turns_count") is not None and                 expected["turns_count"] != visit_turn_counts.get(visit_id):
            stale.append(visit_id)
            continue
        insufficient_visits += bool(analysis.get("insufficient"))
        outcome_total += 1
        outcome_correct += analysis["outcome"]["label"] == expected["expected_outcome"]

        predicted_steps = {
            item["step_id"]: item["status"] for item in analysis["checklist"]
        }
        for step_id, expected_step in expected["expected_steps"].items():
            expected_missed = expected_step["status"] == "missed"
            predicted_missed = predicted_steps.get(step_id) == "missed"
            if expected_missed and predicted_missed:
                tp += 1
                step_counts[step_id]["tp"] += 1
            elif not expected_missed and predicted_missed:
                fp += 1
                step_counts[step_id]["fp"] += 1
            elif expected_missed and not predicted_missed:
                fn += 1
                step_counts[step_id]["fn"] += 1

        turn_count = visit_turn_counts[visit_id]
        evidence_lists = [analysis["outcome"].get("evidence", [])]
        evidence_lists += [item.get("evidence", []) for item in analysis["checklist"]]
        evidence_lists += [
            item.get("evidence", []) for item in analysis.get("refusal_reasons", [])
        ]
        conclusions = [analysis["outcome"]]
        conclusions += [
            item
            for item in analysis["checklist"]
            if item["status"] in {"done", "partial"}
        ]
        conclusions += analysis.get("refusal_reasons", [])
        for conclusion in conclusions:
            conclusion_total += 1
            indices = conclusion.get("evidence", [])
            if not indices or any(idx < 0 or idx >= turn_count for idx in indices):
                unsupported_conclusions += 1
        for indices in evidence_lists:
            for idx in indices:
                grounded_total += 1
                grounded_items += 0 <= idx < turn_count

    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    f1 = safe_div(2 * precision * recall, precision + recall)
    per_step_f1 = {}
    for step_id, counts in sorted(step_counts.items()):
        step_precision = safe_div(counts["tp"], counts["tp"] + counts["fp"])
        step_recall = safe_div(counts["tp"], counts["tp"] + counts["fn"])
        per_step_f1[step_id] = round(
            safe_div(2 * step_precision * step_recall, step_precision + step_recall),
            3,
        )
    if stale or not outcome_total:
        return {
            "shift_id": shift_id,
            "visits": outcome_total,
            "error": ("прогон сделан по другой версии датасета: у части визитов "
                      "совпал только идентификатор, а реплики другие. Метрики по "
                      "такому файлу сравнивают разные диалоги — нужно перепрогнать "
                      "смену через tools/run_analysis.py"),
            "stale_visits": len(stale),
            "stale_examples": stale[:5],
            "skipped_unknown": len(skipped_unknown),
            "skipped_examples": skipped_unknown[:5],
        }

    return {
        "shift_id": shift_id,
        "visits": outcome_total,
        "skipped_unknown": len(skipped_unknown),
        "outcome_accuracy": round(safe_div(outcome_correct, outcome_total), 3),
        "missed_steps_precision": round(precision, 3),
        "missed_steps_recall": round(recall, 3),
        "missed_steps_f1": round(f1, 3),
        "missed_steps_f1_by_step": per_step_f1,
        "grounded_evidence_rate": round(
            safe_div(grounded_items, grounded_total), 3
        ),
        "unsupported_conclusion_rate": round(
            safe_div(unsupported_conclusions, conclusion_total), 3
        ),
        "insufficient_visit_rate": round(
            safe_div(insufficient_visits, outcome_total), 3
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate saved analysis.")
    parser.add_argument(
        "result",
        nargs="?",
        default="out/kukuevo-2026-06-11.json",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Evaluate every saved shift in out/.",
    )
    args = parser.parse_args()
    if args.all:
        metrics = [evaluate(path) for path in sorted((ROOT / "out").glob("*.json"))]
    else:
        metrics = evaluate(ROOT / args.result)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
