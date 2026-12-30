import tempfile
import unittest
from pathlib import Path

from core.store import SQLiteStore


class SQLitePersistenceTests(unittest.TestCase):
    def test_review_decision_persists_and_has_before_after_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(str(Path(tmp) / "test.db"))
            record = {
                "record_id": "R-1", "raw_record": {"address": "1 Main"},
                "normalized_record": {"address": "1 Main"},
                "issues": [{"code": "ZIP_MISSING"}], "changes": [],
                "duplicate_group": None, "duplicate_type": None, "status": "needs_review",
            }
            batch_id = store.create_batch("sample.csv", [record], {"total": 1, "issue_counts": {"ZIP_MISSING": 1}})
            saved = store.list_records(batch_id=batch_id, status="needs_review")[0]
            store.update_record(saved["id"], "approved", {"address": "1 Main", "zip": "75236"}, [], "Reviewer", "Verified from source document")
            persisted = store.list_records(batch_id=batch_id)[0]
            self.assertEqual(persisted["status"], "approved")
            self.assertEqual(persisted["normalized_record"]["zip"], "75236")
            events = store.audit_for_batch(batch_id)
            self.assertEqual(len(events), 1)
            self.assertIn("ZIP_MISSING", [x["code"] for x in events[0]["before_state"]["issues"]])
            self.assertEqual(events[0]["after_state"]["issues"], [])


if __name__ == "__main__":
    unittest.main()
