"""Navigation for one connected screen. A new connection starts on the list."""
from PIL import Image

import display


class View:
    def __init__(self, source):
        self.source = source
        self.running = 0
        self.screen = "list"
        self.page = 0
        self._list_page = 0
        self._tasks = []
        self._detail = None
        self._pages = []
        self._drawn = None

    def _error(self, message):
        self.screen = "error"
        self.page = 0
        self._detail = None
        self._pages = []
        key = ("error", message)
        if key == self._drawn:
            return None
        frame = display.render_message(message, "轻触返回，稍后自动重试")
        self._drawn = key
        return frame

    def _list(self):
        count = max(1, (len(self._tasks) + 2) // 3)
        self.page = self._list_page = min(max(0, self._list_page), count - 1)
        self.screen = "list"
        self._detail = None
        self._pages = []
        start = self.page * 3
        visible = self._tasks[start:start + 3]
        key = ("list", self.page, count, self.running, visible)
        if key == self._drawn:
            return None
        frame = display.render_list(self._tasks, self.page)
        self._drawn = key
        return frame

    def _refresh(self, *, returning=False):
        try:
            # Source objects may mutate or reorder between polls. Keep the actual
            # displayed identities until the next frame is ready for the device.
            tasks = [dict(t) for t in self.source.list_tasks()]
            self.running = sum(t["status"] == "running" for t in tasks)
        except Exception:
            return self._error("暂时无法读取任务")
        if self.screen == "detail" and not returning:
            # Keep the opened response stable. Finishing in the background must
            # not silently change a normal Back button into a read receipt.
            return None
        self._tasks = tasks
        return self._list()

    def _open(self, row):
        index = self.page * 3 + row
        if index >= len(self._tasks):
            return None
        task = self._tasks[index]
        try:
            text = self.source.detail(task["id"])
        except Exception:
            return self._error("暂时无法读取结果")
        if not text or not text.strip():
            return self._error("结果还未就绪")
        pages = display.paginate(task, text)
        if not pages or not any(p.strip() for p in pages):
            return self._error("结果还未就绪")
        frame = display.render_detail(task, pages, 0)
        self.screen = "detail"
        self._detail = task
        self._pages = pages
        self.page = 0
        self._drawn = ("detail", task["id"], 0)
        return frame

    def _back(self):
        if self._detail["status"] in display.TERMINAL:
            try:
                self.source.ack(self._detail["id"])
            except Exception:
                return self._error("已读未保存")
        return self._refresh(returning=True)

    def _turn(self, delta):
        if self.screen == "list":
            self._list_page += delta
            return self._list()
        page = self.page + delta
        if not 0 <= page < len(self._pages):
            return None
        frame = display.render_detail(self._detail, self._pages, page)
        self.page = page
        self._drawn = ("detail", self._detail["id"], page)
        return frame

    def handle(self, action: str, x: int = 0, y: int = 0) -> Image.Image | None:
        """Return a new frame only when the visible content or page changes."""
        if action not in ("poll", "tap", "next", "prev"):
            raise ValueError("unknown view action")
        if action == "poll" or self._drawn is None or self.screen == "error":
            return self._refresh()
        if action in ("next", "prev"):
            return self._turn(1 if action == "next" else -1)
        if not (0 <= x < display.SIZE and 0 <= y < display.SIZE):
            return None
        if self.screen == "list":
            if 86 <= y < 194:
                return self._open((y - 86) // 36)
            if y >= 194:
                return self._turn(-1 if x < 120 else 1)
        elif y >= 174:
            if 78 <= x < 162:
                return self._back()
            return self._turn(-1 if x < 78 else 1)
        return None
