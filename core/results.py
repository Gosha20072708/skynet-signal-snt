"""Versioned, validated results used by both the CLI and the learning screens."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from core.data import ROOT, load_catalog, load_script
from core.aggregate import aggregate_shift
from core.models import Shift, VisitAnalysis
from core.validate import validate_analysis
from llm.client import DEFAULT_MODEL


def context_digest(script: dict, catalog: dict) -> str:
    return hashlib.sha256(json.dumps({"script": script, "catalog": catalog, "model": DEFAULT_MODEL},
                                      sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def result_path(shift_id: str, directory: Path | None = None) -> Path:
    if re.fullmatch(r"[A-Za-z0-9_-]{1,100}", shift_id):
        name = shift_id
    else:
        name = "shift-" + hashlib.sha256(shift_id.encode()).hexdigest()[:24]
    return (directory or ROOT / "out") / f"{name}.json"


def validate_result(shift: Shift, analyses: list[VisitAnalysis], script: dict) -> None:
    ids = [v.visit_id for v in shift.visits]
    if len(set(ids)) != len(ids) or [a.visit_id for a in analyses] != ids:
        raise ValueError("Разборы не соответствуют составу и порядку визитов")
    for visit, analysis in zip(shift.visits, analyses):
        if len({t.idx for t in visit.turns}) != len(visit.turns):
            raise ValueError("Повторяются индексы реплик")
        errors = validate_analysis(analysis, turn_indices={t.idx for t in visit.turns},
                                   allowed_steps={s['id'] for s in script['stages']})
        if errors:
            raise ValueError("; ".join(errors))


def load_result(shift: Shift, *, directory: Path | None = None,
                script: dict | None = None, catalog: dict | None = None) -> list[VisitAnalysis] | None:
    path = result_path(shift.shift_id, directory)
    if not path.exists():
        return None
    script = script if script is not None else load_script()
    catalog = catalog if catalog is not None else load_catalog()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("context_digest") != context_digest(script, catalog):
            return None
        if Shift.model_validate(payload['shift']).model_dump() != shift.model_dump():
            return None
        analyses = [VisitAnalysis.model_validate(a) for a in payload['analyses']]
        validate_result(shift, analyses, script)
        return analyses
    except (ValueError, KeyError, TypeError):
        return None


def save_result(shift: Shift, analyses: list[VisitAnalysis], *, directory: Path | None = None,
                script: dict | None = None, catalog: dict | None = None) -> Path:
    script = script if script is not None else load_script()
    catalog = catalog if catalog is not None else load_catalog()
    validate_result(shift, analyses, script)
    path = result_path(shift.shift_id, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"shift": shift.model_dump(), "analyses": [a.model_dump() for a in analyses],
               "context_digest": context_digest(script, catalog),
               "summary": aggregate_shift(shift.shift_id, analyses,
                   manager_by_visit={v.visit_id: v.manager for v in shift.visits}).model_dump()}
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8") as f:
            tmp = Path(f.name)
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()
    return path
