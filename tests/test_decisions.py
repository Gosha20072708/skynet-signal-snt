import tempfile
import unittest
from pathlib import Path

from core.decisions import delete_decision, load_decisions, save_decision


class DecisionsTest(unittest.TestCase):
    def test_persists_updates_and_deletes_decision(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "review.sqlite"
            save_decision("visit-1", "needs", "confirmed", path=path)
            self.assertEqual(
                load_decisions(path=path)[("visit-1", "needs")],
                "confirmed",
            )

            save_decision("visit-1", "needs", "dismissed", path=path)
            self.assertEqual(
                load_decisions(path=path)[("visit-1", "needs")],
                "dismissed",
            )

            delete_decision("visit-1", "needs", path=path)
            self.assertEqual(load_decisions(path=path), {})


if __name__ == "__main__":
    unittest.main()
