from __future__ import annotations

from core.models import VisitAnalysis


ALLOWED_REFUSAL_CODES = {
    "price_total",
    "price",
    "think_later",
    "timing",
    "trust",
    "competitor",
    "no_clear_next_step",
    "unknown",
}


def validate_analysis(
    analysis: VisitAnalysis,
    *,
    turn_indices: set[int],
    allowed_steps: set[str],
) -> list[str]:
    """Return grounding and contract errors without mutating the analysis."""
    errors: list[str] = []

    def check_indices(path: str, indices: list[int]) -> None:
        for idx in indices:
            if idx not in turn_indices:
                errors.append(f"{path} contains invalid turn index {idx}")

    check_indices("outcome.evidence", analysis.outcome.evidence)
    if not analysis.outcome.evidence:
        errors.append("outcome.evidence is required")

    seen_steps: set[str] = set()
    for position, item in enumerate(analysis.checklist):
        path = f"checklist[{position}]"
        if item.step_id not in allowed_steps:
            errors.append(f"{path}.step_id is unknown: {item.step_id}")
        if item.step_id in seen_steps:
            errors.append(f"{path}.step_id is duplicated: {item.step_id}")
        seen_steps.add(item.step_id)
        if item.status in {"done", "partial"} and not item.evidence:
            errors.append(f"{path}.evidence is required for {item.status}")
        check_indices(f"{path}.evidence", item.evidence)

    for missing_step in sorted(allowed_steps - seen_steps):
        errors.append(f"checklist is missing step: {missing_step}")

    for position, reason in enumerate(analysis.refusal_reasons):
        if reason.code not in ALLOWED_REFUSAL_CODES:
            errors.append(
                f"refusal_reasons[{position}].code is unknown: {reason.code}"
            )
        if not reason.evidence:
            errors.append(f"refusal_reasons[{position}].evidence is required")
        check_indices(f"refusal_reasons[{position}].evidence", reason.evidence)

    if analysis.break_point is not None:
        check_indices("break_point.turn_idx", [analysis.break_point.turn_idx])

    for position, move in enumerate(analysis.good_moves):
        if not move.evidence:
            errors.append(f"good_moves[{position}].evidence is required")
        check_indices(f"good_moves[{position}].evidence", move.evidence)

    for position, fact in enumerate(analysis.facts):
        check_indices(f"facts[{position}].turn_idx", [fact.turn_idx])

    if analysis.overreach is not None:
        if not analysis.overreach.evidence:
            errors.append("overreach.evidence is required")
        check_indices("overreach.evidence", analysis.overreach.evidence)

    # Эмоциональный срез без опоры на реплики — это гадание, а весь смысл
    # решения в том, что любое утверждение проверяется по цитате.
    if analysis.mood is not None:
        if not analysis.mood.evidence:
            errors.append("mood.evidence is required")
        check_indices("mood.evidence", analysis.mood.evidence)

    return errors
