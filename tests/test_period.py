import unittest
from datetime import date

from core.models import Shift
from core.period import build_scope, select_shifts_for_period


def make_shift(shift_id: str, value: str, village: str, manager: str) -> Shift:
    return Shift.model_validate(
        {
            "shift_id": shift_id,
            "date": value,
            "village": village,
            "manager": manager,
            "visits": [
                {
                    "visit_id": f"{shift_id}-v01",
                    "shift_id": shift_id,
                    "manager": manager,
                    "turns": [
                        {"idx": 0, "speaker": "manager", "text": "Здравствуйте"}
                    ],
                }
            ],
        }
    )


class PeriodTest(unittest.TestCase):
    def setUp(self):
        self.shifts = [
            make_shift("a", "2026-06-10", "СНТ А", "Анна"),
            make_shift("b", "2026-06-11", "СНТ Б", "Борис"),
            make_shift("c", "2026-06-12", "СНТ А", "Анна"),
        ]

    def test_selects_inclusive_period_and_filters_village(self):
        selected = select_shifts_for_period(
            self.shifts,
            date(2026, 6, 10),
            date(2026, 6, 11),
            villages={"СНТ Б"},
        )
        self.assertEqual([item.shift_id for item in selected], ["b"])

    def test_builds_scope_for_multiple_shifts(self):
        scope = build_scope([self.shifts[1], self.shifts[0]])
        self.assertEqual([item.shift_id for item in scope.shifts], ["a", "b"])
        self.assertEqual(len(scope.visits), 2)
        self.assertIn("2 смен", scope.subtitle)
        self.assertEqual(scope.manager_by_visit["a-v01"], "Анна")


if __name__ == "__main__":
    unittest.main()
