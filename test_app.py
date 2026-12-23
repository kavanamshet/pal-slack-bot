import os, time, unittest
from unittest.mock import MagicMock
os.environ["PAL_DB"] = ":memory:"
import app

def park(client, user, text, ahead=3600):
    return app.submit(client, user, "park", {"text": {"v": {"value": text}},
        "when": {"v": {"selected_date_time": int(time.time()) + ahead}}})

class PalTest(unittest.TestCase):
    def setUp(self):
        app.q("DELETE FROM items")
        self.c = MagicMock()
        self.c.chat_scheduleMessage.return_value = {"channel": "D1", "scheduled_message_id": "Q1"}
    def first(self):
        return app.q("SELECT id FROM items")[0][0]
    def test_park_then_done_becomes_win(self):
        self.assertIsNone(park(self.c, "U1", "demo on Friday"))
        app.act(self.c, "U1", "done", self.first())
        self.c.chat_deleteScheduledMessage.assert_called_once()
        self.assertEqual(app.q("SELECT status FROM items"), [("win",)])
    def test_other_user_cannot_touch_or_see(self):
        park(self.c, "U1", "secret worry")
        app.act(self.c, "U2", "drop", self.first())
        self.assertEqual(len(app.q("SELECT * FROM items")), 1)
        self.assertNotIn("secret worry", str(app.home("U2")))
    def test_past_time_rejected(self):
        self.assertIn("when", park(self.c, "U1", "x", -5))
    def test_slack_failure_saves_nothing(self):
        self.c.chat_scheduleMessage.side_effect = RuntimeError
        self.assertIn("when", park(self.c, "U1", "x"))
        self.assertEqual(app.q("SELECT * FROM items"), [])
    def test_forget(self):
        park(self.c, "U1", "x")
        app.forget(self.c, "U1")
        self.assertEqual(app.q("SELECT * FROM items"), [])

if __name__ == "__main__":
    unittest.main()
