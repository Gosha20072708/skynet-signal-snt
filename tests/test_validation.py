import unittest

from core.models import VisitAnalysis
from core.validate import validate_analysis


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.turn_count = 4
        self.allowed_steps = {"greeting", "identify"}

    def test_accepts_analysis_with_grounded_evidence(self):
        analysis = VisitAnalysis.model_validate(
            {
                "visit_id": "demo-v01",
                "outcome": {"label": "thinking", "evidence": [3]},
                "checklist": [
                    {
                        "step_id": "greeting",
                        "status": "done",
                        "evidence": [0],
                        "comment": "Менеджер представился.",
                    },
                    {
                        "step_id": "identify",
                        "status": "missed",
                        "evidence": [],
                        "comment": "Имя посетителя не уточнено.",
                    },
                ],
                "refusal_reasons": [
                    {"code": "think_later", "evidence": [3]}
                ],
                "break_point": {
                    "turn_idx": 3,
                    "why": "Посетитель решил подумать.",
                },
                "good_moves": [
                    {"comment": "Спокойный тон", "evidence": [0]}
                ],
                "facts": [],
                "insufficient": [],
            }
        )

        errors = validate_analysis(
            analysis,
            turn_indices=set(range(self.turn_count)),
            allowed_steps=self.allowed_steps,
        )

        self.assertEqual(errors, [])

    def test_rejects_done_step_without_evidence(self):
        analysis = VisitAnalysis.model_validate(
            {
                "visit_id": "demo-v01",
                "outcome": {"label": "thinking", "evidence": [3]},
                "checklist": [
                    {
                        "step_id": "greeting",
                        "status": "done",
                        "evidence": [],
                        "comment": "Менеджер представился.",
                    }
                ],
                "refusal_reasons": [],
                "good_moves": [],
                "facts": [],
                "insufficient": [],
            }
        )

        errors = validate_analysis(
            analysis,
            turn_indices=set(range(self.turn_count)),
            allowed_steps=self.allowed_steps,
        )

        self.assertIn("checklist[0].evidence is required for done", errors)

    def test_rejects_evidence_outside_transcript(self):
        analysis = VisitAnalysis.model_validate(
            {
                "visit_id": "demo-v01",
                "outcome": {"label": "thinking", "evidence": [10]},
                "checklist": [],
                "refusal_reasons": [],
                "good_moves": [],
                "facts": [],
                "insufficient": [],
            }
        )

        errors = validate_analysis(
            analysis,
            turn_indices=set(range(self.turn_count)),
            allowed_steps=self.allowed_steps,
        )

        self.assertIn("outcome.evidence contains invalid turn index 10", errors)

    def test_rejects_index_missing_from_sparse_transcript(self):
        analysis = VisitAnalysis.model_validate(
            {
                "visit_id": "demo-v01",
                "outcome": {"label": "thinking", "evidence": [1]},
                "checklist": [],
                "refusal_reasons": [],
                "good_moves": [],
                "facts": [],
                "insufficient": [],
            }
        )

        errors = validate_analysis(
            analysis,
            turn_indices={0, 2, 5},
            allowed_steps=set(),
        )

        self.assertIn("outcome.evidence contains invalid turn index 1", errors)

    def test_rejects_refusal_reason_outside_taxonomy(self):
        analysis = VisitAnalysis.model_validate(
            {
                "visit_id": "demo-v01",
                "outcome": {"label": "thinking", "evidence": [3]},
                "checklist": [],
                "refusal_reasons": [
                    {"code": "made_up_reason", "evidence": [3]}
                ],
                "good_moves": [],
                "facts": [],
                "insufficient": [],
            }
        )

        errors = validate_analysis(
            analysis,
            turn_indices=set(range(self.turn_count)),
            allowed_steps=set(),
        )

        self.assertIn(
            "refusal_reasons[0].code is unknown: made_up_reason", errors
        )


if __name__ == "__main__":
    unittest.main()
