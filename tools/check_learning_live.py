"""Prepare real input prompts, or validate learning with the project's GigaChat."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.analyze_visit import analyze_visit, build_visit_prompt
from core.comparison import build_comparison_prompt, explain_pair, find_pairs
from core.data import list_shift_paths, load_catalog, load_script, load_shift
from core.decisions import analysis_fingerprint
from core.models import VisitAnalysis
from llm.client import AIStudioClient, AIStudioError, _load_dotenv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Make real GigaChat requests; otherwise only prepare inputs")
    parser.add_argument("--env", type=Path, help="Optional local .env; credentials are never included in reports")
    parser.add_argument("--first", default="burmaldeevka-2026-07-06-v03")
    parser.add_argument("--second", default="burmaldeevka-2026-07-11-v01")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "learning-validation")
    args = parser.parse_args()
    visits = {v.visit_id: (s, v) for p in list_shift_paths() for s in [load_shift(p)] for v in s.visits}
    if args.first not in visits or args.second not in visits or args.first == args.second:
        parser.error("Укажите две разные консультации из входных смен")
    s1, first = visits[args.first]; s2, second = visits[args.second]
    script, catalog = load_script(), load_catalog()
    args.out.mkdir(parents=True, exist_ok=True)
    for label, visit in (("first", first), ("second", second)):
        prompt = build_visit_prompt(visit, script, catalog)
        prompt += "\nJSON_SCHEMA:\n" + json.dumps(VisitAnalysis.model_json_schema(), ensure_ascii=False)
        (args.out / f"{label}-prompt.txt").write_text(prompt, encoding="utf-8")
    if not args.live:
        print(f"Подготовлены исходные запросы: {args.out}. Живые вызовы не выполнялись.")
        return 0
    if args.env:
        _load_dotenv(args.env)
    client = AIStudioClient()
    analyses = []
    for visit in (first, second):
        print(f"GigaChat: {visit.visit_id}", flush=True)
        analyses.append(analyze_visit(visit, client=client, script=script, catalog=catalog))
    prompt = build_comparison_prompt(first, second, *analyses)
    (args.out / "comparison-prompt.txt").write_text(prompt, encoding="utf-8")
    explanation = explain_pair(first, second, *analyses, client=client)
    candidates = find_pairs([first, second], analyses, coverage_by_visit={
        first.visit_id: s1.coverage, second.visit_id: s2.coverage})
    report = {"model": client.model, "transport": "AI Studio API", "live": True,
              "first_fingerprint": analysis_fingerprint(first, analyses[0]),
              "second_fingerprint": analysis_fingerprint(second, analyses[1]),
              "visits": [first.model_dump(), second.model_dump()],
              "analyses": [a.model_dump() for a in analyses],
              "candidate_found": bool(candidates), "explanation": explanation.model_dump(),
              "note": "Проверка контракта и ссылок. Смысловую достоверность оценивает руководитель."}
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Результат записан: {args.out / 'report.json'}; сопоставимость: {explanation.comparable}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AIStudioError, ValueError) as exc:
        print(f"Проверка не выполнена: {exc}", file=sys.stderr)
        raise SystemExit(2)
