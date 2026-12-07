import os
import tempfile
import unittest

import storage

class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        storage.DB_PATH = os.path.join(self.tmp.name, "test.sqlite3")
        storage.init_db()

    def tearDown(self):
        self.tmp.cleanup()

    def test_task_lifecycle_requires_review(self):
        task = storage.create_task("Test", "Zkontroluj návrh", "developer")
        self.assertEqual(task["status"], "queued")
        claimed = storage.claim_next_task()
        self.assertEqual(claimed["id"], task["id"])
        storage.complete_task(task["id"], "Agent 01", "Návrh řešení")
        waiting = storage.get_task(task["id"])
        self.assertEqual(waiting["status"], "awaiting_approval")
        self.assertIsNone(storage.review_task(task["id"] + 100, "approved"))
        approved = storage.review_task(task["id"], "approved", "Schváleno k dalšímu kroku")
        self.assertEqual(approved["status"], "approved")

    def test_claim_is_empty_when_queue_is_empty(self):
        self.assertIsNone(storage.claim_next_task())

if __name__ == "__main__":
    unittest.main()
