"""Offline regression coverage for the junction between Codex and the inbox."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

if __package__:
    from .source import Source
else:
    from source import Source


class InboxTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.state = self.home / "monitor"
        self.now = int(time.time())
        env = patch.dict(os.environ, CODEX_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.meta = sqlite3.connect(self.home / "state_5.sqlite", isolation_level=None)
        self.addCleanup(self.meta.close)
        self.db = sqlite3.connect(self.home / "thread_history_1.sqlite", isolation_level=None)
        self.addCleanup(self.db.close)
        self.meta.execute("""create table threads(id text primary key, name text, archived int,
            source text, thread_source text, updated_at int, agent_path text, attached_thread_parent_id text)""")
        self.db.executescript("""
            create table thread_turns(thread_id text,turn_id text,rollout_ordinal int,
                status text,started_at int,completed_at int, final_agent_item_id text);
            create table thread_items(thread_id text,turn_id text,rollout_ordinal int, item_id text,
                item_type text, item_json text);
        """)
        self.monitor = Source(self.state)

    def chat(self, name, *, kind="user", parent=None, age=1, archived=0):
        self.meta.execute("insert into threads values (?,?,?,'vscode',?,?,NULL,?)",
                          (name, name, archived, kind, self.now - age, parent))
        self.turn(name, 1, age)

    def turn(self, name, number, age=1):
        self.db.execute("insert into thread_turns values (?,?,?,'inProgress',?,NULL,NULL)",
                        (name, str(number), number * 10, self.now - age))

    def finish(self, name, number, status="completed", *, offset=10):
        self.db.execute("""update thread_turns set status=?, completed_at=?, final_agent_item_id='answer'
                           where thread_id=? and turn_id=?""", (status, self.now + offset, name, str(number)))

    def item(self, name, number, kind, body, item_id="answer", offset=1):
        self.db.execute("insert into thread_items values (?,?,?,?,?,?)", (
            name, str(number), number * 10 + offset, item_id, kind, json.dumps(body)))

    def test_one_active_turn_per_live_user_chat(self):
        self.chat("primary")
        self.turn("primary", 2)
        self.chat("orphan", age=3600)
        self.chat("worker", kind="subagent")
        self.chat("schedule", kind="automation")
        self.chat("attached", parent="primary")
        self.chat("archived", archived=1)
        self.chat("past")
        self.finish("past", 1, offset=-1)
        self.chat("stale")
        self.turn("stale", 2)
        self.finish("stale", 2, offset=-1)
        active, = self.monitor.list_tasks()
        self.assertEqual((active["title"], active["status"]), ("primary", "running"))
        self.monitor.ack(active["id"])
        self.assertEqual(self.monitor.list_tasks(), [active])

    def test_independent_turns_during_disconnect_and_read_ack_after_restart(self):
        self.chat("New draft")
        first, = self.monitor.list_tasks()
        self.finish("New draft", 1)
        self.item("New draft", 1, "agentMessage", {"text": "Saved [file.pdf](<C:/private/user/file.pdf>)"})
        self.turn("New draft", 2)
        restored = Source(self.state)
        finished, current = restored.list_tasks()
        self.assertEqual(first["id"], finished["id"])
        self.assertEqual((finished["status"],current["status"]), ("completed", "running"))
        self.assertEqual(restored.detail(first["id"]), "Saved file.pdf")
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(restored.ack, first["id"]).result()
            self.assertEqual(pool.submit(restored.list_tasks).result(), [current])
        restored = Source(self.state)
        self.assertEqual(restored.list_tasks(), [current])
        self.finish("New draft", 2)
        second, = restored.list_tasks()
        with self.assertRaises(LookupError):
            restored.detail(second["id"])
        self.assertEqual(restored.list_tasks(), [second])
        self.item("New draft", 2, "agentMessage", {"text": "Latest result"})
        self.assertEqual(restored.detail(second["id"]), "Latest result")
        restored.ack(second["id"])
        self.assertEqual(Source(self.state).list_tasks(), [])
        persisted = restored.state_file.read_text(encoding="utf-8")
        self.assertNotIn("New draft", persisted)
        self.assertNotIn("file.pdf", persisted)
        self.assertEqual(set(json.loads(persisted)), {"since", "read"})

    def test_pending_question_does_not_count_as_running_or_stay_after_reply(self):
        self.chat("Review")
        self.item("Review", 1, "agentMessage", {"questions": [{"title": "Choose one"}]})
        self.db.execute("update thread_turns set final_agent_item_id='answer'")
        waiting, = self.monitor.list_tasks()
        self.assertEqual(waiting["status"], "waiting")
        self.assertIn("Choose one", self.monitor.detail(waiting["id"]))
        self.item("Review", 1, "userMessage", {}, item_id="reply", offset=2)
        current, = self.monitor.list_tasks()
        self.assertEqual(current["status"], "running")
        self.item("Review", 1, "commandExecution", {"status":"waitingForApproval"}, "review", 3)
        self.assertEqual(self.monitor.list_tasks()[0]["status"], "waiting")

    def test_failed_and_interrupted_turns_are_not_successful(self):
        self.monitor.list_tasks()
        for i, status in enumerate(("failed","interrupted")):
            self.chat(status)
            self.finish(status, 1, status, offset=10+i)
        results = self.monitor.list_tasks()
        self.assertEqual([r["status"] for r in results], ["interrupted","failed"])
        for r in results:
            self.assertTrue(self.monitor.detail(r["id"]))
            self.monitor.ack(r["id"])
        self.assertFalse(self.monitor.list_tasks())

    def test_redaction_and_unknown_item(self):
        self.monitor.list_tasks()
        name = "Review: employee@example.org"
        self.chat(name)
        self.finish(name, 1)
        self.item(name, 1, "agentMessage", {"text": """Done
Password: EXAMPLE-PASSWORD
https://example.org/?secret=abcdef
Bearer sample.fake.value
路径 C:\\Users\\Admin\\Documents\\file.txt
验证码：818201
"""})
        task, = self.monitor.list_tasks()
        self.assertNotIn("employee@example.org", task["title"])
        detail = self.monitor.detail(task["id"])
        self.assertIn("Done", detail)
        self.assertIn("file.txt", detail)
        for fragment in ("EXAMPLE-PASSWORD", "example.org", "sample.fake", "Admin", "818201"):
            self.assertNotIn(fragment, detail)
        with self.assertRaises(LookupError):
            self.monitor.detail("random")


if __name__ == "__main__":
    unittest.main()
