"""Synthetic integration checks for the Codex round task display."""
import unittest

from view import View


def item(k, status="running"):
    return dict(id=k, title="测试任务" + k, status=status, time="20:36")


class Synthetic:
    def __init__(self):
        self.items = [item("a", "completed"), item("b"), item("c"), item("d", "waiting")]
        self.acks = []
        self.opened = []
        self.error = False
        self.body = "任务已处理完成。" * 40

    def list_tasks(self):
        if self.error:
            raise OSError("synthetic failure")
        return self.items

    def detail(self, task_id):
        self.opened.append(task_id)
        return self.body

    def ack(self, task_id):
        if self.error:
            raise OSError("synthetic write failure")
        self.acks.append(task_id)
        self.items = [t for t in self.items if t["id"] != task_id]


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        self.v = View(self.s)
        self.assertEqual(self.v.handle("poll").size, (240, 240))
        self.assertEqual(self.v.running, 2)

    def test_rows_use_displayed_identity_not_fresh_position(self):
        self.assertIsNone(self.v.handle("poll"))
        self.s.items.insert(0, item("z", "completed"))
        self.v.handle("tap", 98, 104)
        self.assertEqual(self.s.opened, ["a"])
        self.assertEqual(self.v.screen, "detail")
        self.v.handle("tap", 168, 197)
        self.assertEqual(self.v.page, 1)
        self.v.handle("tap", 64, 195)
        self.assertEqual(self.v.page, 0)
        self.assertFalse(self.s.acks)
        self.v.handle("tap", 120, 200)
        self.assertEqual(self.s.acks, ["a"])
        self.assertEqual(self.v.screen, "list")
        self.assertEqual(self.v.running, 2)

    def test_finished_while_reading_does_not_disappear(self):
        self.v.handle("tap", 119, 140)
        self.s.items[1]["status"] = "completed"
        self.v.handle("poll")
        self.assertEqual(self.v.running, 1)
        self.v.handle("tap", 120, 200)
        self.assertEqual(self.v.screen, "list")
        self.assertFalse(self.s.acks)
        self.v.handle("tap", 119, 140)
        self.v.handle("tap", 120, 200)
        self.assertEqual(self.s.acks, ["b"])

    def test_page_edges_waiting_task_and_shrinking_list(self):
        self.assertIsNone(self.v.handle("prev"))
        self.v.handle("tap", 160, 210)
        self.assertEqual(self.v.page, 1)
        self.assertIsNone(self.v.handle("next"))
        self.assertIsNone(self.v.handle("tap", 105, 134))
        self.v.handle("tap", 90, 106)
        self.assertEqual(self.s.opened, ["d"])
        self.v.handle("next")
        self.assertEqual(self.v.page, 1)
        self.v.handle("prev")
        self.assertEqual(self.v.page, 0)
        self.v.handle("tap", 120, 200)
        self.assertEqual(self.v.page, 1)
        self.assertFalse(self.s.acks)
        self.s.items.pop()
        self.v.handle("poll")
        self.assertEqual(self.v.page, 0)

    def test_result_unavailable_and_recovery(self):
        self.s.body = " "
        self.v.handle("tap", 115, 110)
        self.assertEqual(self.v.screen, "error")
        self.v.handle("tap", 120, 200)
        self.assertFalse(self.s.acks)
        self.assertEqual(self.v.screen, "list")
        self.s.body = "现在可用了"
        self.v.handle("tap", 100, 110)
        self.s.error = True
        self.v.handle("tap", 120, 200)
        self.assertFalse(self.s.acks)
        self.assertEqual(self.v.screen, "error")
        self.v.handle("poll")
        self.assertEqual(self.v.screen, "error")
        self.s.error = False
        self.v.handle("poll")
        self.assertEqual(self.v.screen, "list")
        self.assertEqual(self.v.running, 2)
        self.assertFalse(self.s.acks)

    def test_transient_source_error_never_displays_a_zero_count(self):
        self.s.error = True
        self.assertIsNotNone(self.v.handle("poll"))
        self.assertEqual(self.v.screen, "error")
        self.assertIsNone(self.v.handle("poll"))
        self.assertEqual(self.v.running, 2)
        self.s.error = False
        self.s.items.clear()
        self.assertIsNotNone(self.v.handle("poll"))
        self.assertEqual((self.v.screen, self.v.running), ("list", 0))
        self.assertIsNone(self.v.handle("tap", 100, 104))


if __name__ == "__main__":
    unittest.main()
