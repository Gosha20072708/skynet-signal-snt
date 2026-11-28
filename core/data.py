from __future__ import annotations

import json
from pathlib import Path

import yaml

from core.models import Shift


ROOT = Path(__file__).resolve().parents[1]


def load_shift(path: str | Path) -> Shift:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return Shift.model_validate(payload)


def load_demo_shift() -> Shift:
    return load_shift(ROOT / "data" / "shifts" / "kukuevo-2026-06-11.json")


def list_shift_paths() -> list[Path]:
    return sorted((ROOT / "data" / "shifts").glob("*.json"))


def load_script() -> dict:
    return yaml.safe_load(
        (ROOT / "config" / "script.yaml").read_text(encoding="utf-8")
    )


def load_catalog() -> dict:
    return json.loads(
        (ROOT / "data" / "catalog" / "skynet_catalog.json").read_text(
            encoding="utf-8"
        )
    )
