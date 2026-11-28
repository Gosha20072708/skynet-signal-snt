"""Export current validated pipeline results for the static dashboard. No LLM calls."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path


def export(project: Path, output: Path, *, results: Path | None = None) -> dict:
    project = project.resolve()
    if not (project / "core" / "results.py").is_file():
        raise ValueError("Укажите корень проекта SkyNet Signal через --project")
    sys.path.insert(0, str(project))
    from core.data import load_catalog, load_script, load_shift
    from core.results import load_result

    script, catalog = load_script(), load_catalog()
    rows, analysed_shifts = [], 0
    for path in sorted((project / "data" / "shifts").glob("*.json")):
        shift = load_shift(path)
        analyses = load_result(shift, directory=results, script=script, catalog=catalog)
        by_id = {a.visit_id: a.model_dump() for a in analyses or []}
        analysed_shifts += analyses is not None
        for visit in shift.visits:
            rows.append({**visit.model_dump(), "village": shift.village, "date": shift.date,
                         "coverage": shift.coverage, "analysis": by_id.get(visit.visit_id)})
    if not rows:
        raise ValueError("В data/shifts не найдено разговоров")
    payload = {"schemaVersion": 1, "title": "Разборы SkyNet Signal из текущего проекта",
               "provenance": "pipeline_export", "records": rows}
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=output.parent, suffix=".tmp",
                                         encoding="utf-8", delete=False) as f:
            tmp = Path(f.name)
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, output)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()
    return {"visits": len(rows), "analysed_visits": sum(r["analysis"] is not None for r in rows),
            "analysed_shifts": analysed_shifts, "output": str(output.resolve())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(export(args.project, args.output, results=args.results), ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Экспорт не выполнен: {exc}\n")


if __name__ == "__main__":
    main()
