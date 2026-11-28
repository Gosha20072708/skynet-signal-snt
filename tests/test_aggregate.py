import unittest

from core.aggregate import aggregate_shift
from core.models import VisitAnalysis


class AggregateShiftTest(unittest.TestCase):
    def test_builds_manager_summary_from_visit_results(self):
        analyses = [
            VisitAnalysis.model_validate(
                {
                    "visit_id": "demo-v01",
                    "outcome": {"label": "application", "evidence": [5]},
                    "checklist": [
                        {
                            "step_id": "needs",
                            "status": "done",
                            "evidence": [2],
                            "comment": "Потребности выяснены.",
                        }
                    ],
                    "refusal_reasons": [],
                    "good_moves": [
                        {"comment": "Уточнил потребности", "evidence": [2]}
                    ],
                    "facts": [],
                    "insufficient": [],
                }
            ),
            VisitAnalysis.model_validate(
                {
                    "visit_id": "demo-v02",
                    "outcome": {"label": "thinking", "evidence": [7]},
                    "checklist": [
                        {
                            "step_id": "needs",
                            "status": "missed",
                            "evidence": [],
                            "comment": "Не выяснил сценарий использования.",
                        }
                    ],
                    "refusal_reasons": [
                        {"code": "price_total", "evidence": [6, 7]}
                    ],
                    "good_moves": [],
                    "facts": [],
                    "insufficient": [],
                }
            ),
        ]

        summary = aggregate_shift("demo-shift", analyses)

        self.assertEqual(summary.total_visits, 2)
        self.assertEqual(summary.outcome_counts["application"], 1)
        self.assertEqual(summary.outcome_counts["thinking"], 1)
        self.assertEqual(summary.step_gaps[0].step_id, "needs")
        self.assertEqual(summary.step_gaps[0].visit_ids, ["demo-v02"])
        self.assertEqual(summary.top_refusal_reasons[0].code, "price_total")
        self.assertTrue(summary.next_shift_plan)

    def test_dismissed_finding_is_not_used_in_plan(self):
        analysis = VisitAnalysis.model_validate(
            {
                "visit_id": "demo-v01",
                "outcome": {"label": "thinking", "evidence": [3]},
                "checklist": [
                    {
                        "step_id": "needs",
                        "status": "missed",
                        "evidence": [],
                        "comment": "Не выяснил потребности.",
                    },
                    {
                        "step_id": "summary",
                        "status": "missed",
                        "evidence": [],
                        "comment": "Не подвёл итог.",
                    },
                ],
            }
        )

        summary = aggregate_shift(
            "demo-shift",
            [analysis],
            dismissed_findings={("demo-v01", "needs")},
        )

        self.assertEqual([item.step_id for item in summary.step_gaps], ["summary"])


if __name__ == "__main__":
    unittest.main()
