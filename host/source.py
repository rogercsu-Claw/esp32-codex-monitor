"""Read the local Codex desktop projection without changing its read receipts.

The only durable monitor state is a pairing cut-off and opaque, acknowledged
turn IDs. Never persist titles, final replies, prompts or command text here.
"""
from contextlib import closing, contextmanager
from datetime import datetime
from hashlib import blake2s
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import RLock
import time


_TERMINAL = frozenset(("completed", "failed", "interrupted"))
_ACTIVITY = {
    "commandExecution": "执行本机命令",
    "fileChange": "修改文件",
    "webSearch": "查阅资料",
    "mcpToolCall": "调用工具",
    "imageView": "查看图片",
    "imageGeneration": "生成图片",
    "subAgentActivity": "处理并行任务",
    "collabAgentToolCall": "处理并行任务",
    "userMessage": "收到新请求",
    "agentMessage": "更新进展",
    "reasoning": "处理任务",
    "contextCompaction": "整理上下文",
    "plan": "更新计划",
}
# Read the small turn table first. Never scan the large item_json table.
# Terminal turns are independent inbox entries, even when the same chat
# already has a newer active turn.
_TASKS = """
SELECT u.thread_id, u.turn_id, u.status, u.started_at, u.completed_at,
       u.final_agent_item_id, t.name, t.updated_at
  FROM thread_turns AS u JOIN meta.threads AS t ON t.id = u.thread_id
 WHERE t.archived = 0
   AND t.source IN ('vscode','cli')
   AND t.thread_source = 'user'
   AND t.agent_path IS NULL AND t.attached_thread_parent_id IS NULL
   AND ((u.status IN ('completed','failed','interrupted') AND u.completed_at >= ?)
        OR (u.status = 'inProgress' AND u.rollout_ordinal =
            (SELECT MAX(v.rollout_ordinal) FROM thread_turns AS v
              WHERE v.thread_id = u.thread_id)))
 ORDER BY COALESCE(u.completed_at, u.started_at) DESC, u.rollout_ordinal DESC
"""
# Keep link labels, not local paths or signed URL targets. Strip common
# credential formats before the text is handed to the display renderer.
_LINK = re.compile(r"!?\[([^\]\n]*)\]\((?:<[^>]*>|[^)\n]*)\)")
_PATH = re.compile(r"(?i)(?:\b[A-Z]:[\\/]|/(?:home|Users)/)[^\s<>，。；]+")
_SECRET = re.compile(
    r"(?i)(?:\b(?:sk-[\w-]{12,}|gh[pousr]_[\w-]{12,}|github_pat_[\w-]{12,}"
    r"|AKIA[A-Z0-9]{16}|eyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]+)\b"
    r"|\b(?:bearer|basic)\s+[\w./+=-]{5,}"
    r"|(?:api[-_ ]?key|[a-z_]{0,32}token|password|passwd|secret|cookie|authorization|验证码|密钥|密码|配对码)"
    r"[\x22\x27\x60\s]*(?:[:：=]|\b(?:is)\b|为|是)\s*[^\n，。；;]+"
    r"|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?<!\d)1[3-9]\d{9}(?!\d))"
)


def _display_text(value):
    text = _LINK.sub(r"\1", value or "")
    text = re.sub(r"(?i)\b(?:https?|file)://[^\s<>，。；]+", "[链接]", text)
    text = _PATH.sub(lambda m: re.split(r"[\\/]", m[0])[-1] or "[路径]", text)
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)",
                  "[已隐藏]", text, flags=re.S)
    text = _SECRET.sub("[已隐藏]", text)
    text = re.sub(r"(?m)^#{1,6} +", "", text)
    text = text.replace("**", "").replace(chr(96), "")
    return re.sub(r"\n{3,}", "\n\n", text.replace("\r", "")).strip()


def _task_id(row):
    identity = (row["thread_id"] + "\0" + row["turn_id"]).encode()
    return blake2s(identity, digest_size=10).hexdigest()


def _active(home, row, now):
    # On Windows, a live local Codex writer holds an exclusive lock. A plain
    # leftover file is not enough. Probe a single byte read-only, never lock
    # or write the file. A short activity window covers writer hand-offs.
    if os.name == "nt":
        path = home / "thread-writer-locks" / (row["thread_id"] + ".lock")
        try:
            with path.open("rb") as stream:
                stream.read(1)
        except PermissionError:
            return True
        except FileNotFoundError:
            pass
    return max(row["updated_at"] or 0, row["started_at"] or 0) >= now - 120


def _activity(db, row):
    args = row["thread_id"], row["turn_id"]
    # The last question can still be the final_agent_item_id after the
    # user has answered. Ignore it as soon as a reply arrives.
    if row["final_agent_item_id"]:
        question = db.execute("""
            SELECT json_extract(i.item_json, '$.questions[0].title')
              FROM thread_items AS i
             WHERE i.thread_id=? AND i.turn_id=? AND i.item_id=?
               AND json_array_length(i.item_json,'$.questions') > 0
               AND NOT EXISTS (SELECT 1 FROM thread_items AS n
                   WHERE n.thread_id=i.thread_id AND n.turn_id=i.turn_id
                     AND n.rollout_ordinal>i.rollout_ordinal AND n.item_type='userMessage')
        """, (*args, row["final_agent_item_id"])).fetchone()
        if question:
            return "waiting", _display_text(question[0]) or "等待你在 Codex 中回复。"
    last = db.execute("""
        SELECT item_type, CASE WHEN item_type IN
          ('commandExecution','fileChange','mcpToolCall','dynamicToolCall','requestUserInput')
          THEN json_extract(item_json,'$.status') END AS state
          FROM thread_items WHERE thread_id=? AND turn_id=?
         ORDER BY rollout_ordinal DESC LIMIT 1
    """, args).fetchone()
    if last and (last["state"] in ("waitingForApproval", "waitingForUserInput", "pendingApproval")
                 or (last["item_type"] == "requestUserInput" and last["state"] != "completed")):
        return "waiting", "请在 Codex 中查看待确认事项。"
    action = _ACTIVITY.get(last["item_type"] if last else None, "处理任务")
    return "running", "最近活动：" + action + "。"


class Source:
    """Serial callers may use different threads between requests."""

    def __init__(self, state_dir: Path):
        self.home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        self.state_dir = Path(state_dir)
        self.state_file = self.state_dir / "codex-inbox.json"
        self._lock = RLock()
        self._entries = {}
        self._since = None
        self._read = set()
        if self.state_file.exists():
            saved = json.loads(self.state_file.read_text(encoding="utf-8"))
            self._since = int(saved["since"])
            self._read = set(saved["read"])

    @contextmanager
    def _connect(self):
        uri = (self.home / "thread_history_1.sqlite").resolve().as_uri() + "?mode=ro"
        meta = (self.home / "state_5.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=1.0)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("ATTACH DATABASE ? AS meta", (meta,))
            db.execute("BEGIN")
            yield db

    def _save(self, since, seen):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        data = json.dumps({"since": since, "read": sorted(seen)}, separators=(",", ":"))
        tmp.write_text(data, encoding="utf-8")
        tmp.replace(self.state_file)
        self._since, self._read = since, seen

    def list_tasks(self) -> list[dict]:
        with self._lock, self._connect() as db:
            now = int(time.time())
            first = self._since is None
            since = now if first else self._since
            entries = {}
            boundary = set()
            completed, active = [], []
            for row in db.execute(_TASKS, (since,)):
                task_id = _task_id(row)
                if task_id in self._read:
                    continue
                status = row["status"]
                terminal = status in _TERMINAL
                if terminal and first:
                    # Don't replay turns finished before pairing, including
                    # a turn that ended earlier in this same second.
                    boundary.add(task_id)
                    continue
                activity = ""
                if not terminal:
                    if not _active(self.home, row, now):
                        continue
                    status, activity = _activity(db, row)
                stamp = row["completed_at"] if terminal else row["started_at"]
                title = " ".join(_display_text(row["name"]).split()) or "任务 " + task_id[:4]
                entries[task_id] = (row, status, activity)
                item = {"id": task_id, "title": title, "status": status,
                        "time": datetime.fromtimestamp(stamp).strftime("%H:%M") if stamp else "--:--"}
                (completed if terminal else active).append(item)
            if first:
                self._save(since, boundary)
            self._entries = entries
            return completed + active

    def detail(self, id: str) -> str:
        with self._lock:
            if id not in self._entries:
                raise LookupError("任务不在当前列表中")
            row, status, activity = self._entries[id]
            if status not in _TERMINAL:
                return activity
            if status == "failed":
                return "任务执行失败，请在 Codex 中查看错误详情。"
            if status == "interrupted":
                return "任务已中断，未收到完整结果。"
            with self._connect() as db:
                result = db.execute("""
                    SELECT json_extract(i.item_json,'$.text') FROM thread_turns AS u
                      JOIN thread_items AS i ON i.thread_id=u.thread_id AND i.turn_id=u.turn_id
                       AND i.item_id=u.final_agent_item_id
                     WHERE u.thread_id=? AND u.turn_id=? AND u.status='completed'
                       AND i.item_type='agentMessage'
                """, (row["thread_id"], row["turn_id"])).fetchone()
            text = _display_text(result[0]) if result else ""
            if not text:
                raise LookupError("结果暂不可用，请稍后重试")
            return text

    def ack(self, id: str) -> None:
        with self._lock:
            entry = self._entries.get(id)
            if entry is None or entry[1] not in _TERMINAL:
                return
            self._save(self._since, self._read | {id})
            del self._entries[id]
