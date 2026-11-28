from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.aggregate import aggregate_shift
from core.analyze_visit import analyze_visit
from core.data import load_catalog, load_script, load_shift
from llm.client import AIStudioClient, AIStudioError


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze one SkyNet shift.")
    parser.add_argument(
        "shift",
        nargs="?",
        default="data/shifts/kukuevo-2026-06-11.json",
        help="Path to a shift JSON file.",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    shift = load_shift(ROOT / args.shift)
    visits = shift.visits[: args.limit]
    script = load_script()
    catalog = load_catalog()
    client = AIStudioClient()
    analyses = []
    for index, visit in enumerate(visits, start=1):
        print(f"[{index}/{len(visits)}] {visit.visit_id}", flush=True)
        analyses.append(
            analyze_visit(
                visit,
                client=client,
                script=script,
                catalog=catalog,
                force=args.force,
            )
        )

    summary = aggregate_shift(
        shift.shift_id,
        analyses,
        manager_by_visit={visit.visit_id: visit.manager for visit in visits},
    )
    result = {
        "shift": shift.model_dump(),
        "analyses": [item.model_dump() for item in analyses],
        "summary": summary.model_dump(),
    }
    output_path = ROOT / "out" / f"{shift.shift_id}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved: {output_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AIStudioError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
