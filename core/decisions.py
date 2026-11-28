from __future__ import annotations

import sqlite3
import hashlib
import json
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from core.models import Visit, VisitAnalysis


Decision = Literal["confirmed", "dismissed"]
ROOT = Path(__file__).resolve().parents[1]


def _connect(path: str | Path | None = None) -> sqlite3.Connection:
    connection = sqlite3.connect(Path(path) if path else ROOT / "store.sqlite")
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS review_decisions (
            visit_id TEXT NOT NULL,
            step_id TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('confirmed', 'dismissed')),
            comment TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (visit_id, step_id)
        )
        """
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS versioned_reviews (
            visit_id TEXT NOT NULL, step_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
            decision TEXT NOT NULL CHECK(decision IN ('confirmed', 'dismissed')),
            comment TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
            PRIMARY KEY (visit_id, step_id, fingerprint))"""
    )
    return connection


def analysis_fingerprint(visit: Visit, analysis: VisitAnalysis) -> str:
    """A changed transcript OR analysis requires another supervisor review."""
    if visit.visit_id != analysis.visit_id:
        raise ValueError("Разбор относится к другой консультации")
    payload = {"turns": [t.model_dump() for t in visit.turns],
               "analysis": analysis.model_dump()}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@contextmanager
def _open(path: str | Path | None = None):
    connection = _connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def save_decision(
    visit_id: str,
    step_id: str,
    decision: Decision,
    *,
    comment: str = "",
    path: str | Path | None = None,
    fingerprint: str | None = None,
) -> None:
    with _open(path) as connection:
        if fingerprint is not None:
            if not fingerprint:
                raise ValueError("Пустая версия разбора")
            connection.execute(
                """INSERT INTO versioned_reviews VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(visit_id, step_id, fingerprint) DO UPDATE SET
                   decision=excluded.decision, comment=excluded.comment,
                   updated_at=excluded.updated_at""",
                (visit_id, step_id, fingerprint, decision, comment,
                 datetime.now(timezone.utc).isoformat()),
            )
            return
        connection.execute(
            """
            INSERT INTO review_decisions
                (visit_id, step_id, decision, comment, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(visit_id, step_id) DO UPDATE SET
                decision = excluded.decision,
                comment = excluded.comment,
                updated_at = excluded.updated_at
            """,
            (
                visit_id,
                step_id,
                decision,
                comment,
                datetime.now(timezone.utc).isoformat(),
            ),
        )


def delete_decision(
    visit_id: str,
    step_id: str,
    *,
    path: str | Path | None = None,
    fingerprint: str | None = None,
) -> None:
    with _open(path) as connection:
        if fingerprint is not None:
            connection.execute("DELETE FROM versioned_reviews WHERE visit_id=? AND step_id=? AND fingerprint=?",
                               (visit_id, step_id, fingerprint))
            return
        connection.execute(
            "DELETE FROM review_decisions WHERE visit_id = ? AND step_id = ?",
            (visit_id, step_id),
        )


def load_decisions(
    visit_ids: set[str] | None = None,
    *,
    path: str | Path | None = None,
    fingerprints: dict[str, str] | None = None,
) -> dict[tuple[str, str], Decision]:
    with _open(path) as connection:
        if fingerprints is not None:
            rows = connection.execute(
                "SELECT visit_id, step_id, fingerprint, decision FROM versioned_reviews"
            ).fetchall()
            return {(vid, step): decision for vid, step, version, decision in rows
                    if fingerprints.get(vid) == version and (visit_ids is None or vid in visit_ids)}
        rows = connection.execute(
            "SELECT visit_id, step_id, decision FROM review_decisions"
        ).fetchall()
    return {
        (visit_id, step_id): decision
        for visit_id, step_id, decision in rows
        if visit_ids is None or visit_id in visit_ids
    }
