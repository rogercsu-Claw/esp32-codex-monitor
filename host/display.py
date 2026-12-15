"""Pillow renderer for the 240x240 Orbit task display.

All coordinates below are physical pixels, in the same orientation as the touch
events. Only finished RGB frames leave this module.
"""
from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path
import os
import re

from PIL import Image, ImageDraw, ImageFont

SIZE = 240
SCALE = 2
BG = "#061013"
WHITE = "#f4f9fa"
MUTED = "#a2b8bd"
LINE = "#23383e"
BLUE = "#87d6ff"
MINT = "#78f2bd"
AMBER = "#ffc779"
CORAL = "#ffa092"
DIM = "#50636a"
FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
STATUS = {
    "running": ("运行中", BLUE),
    "completed": ("已完成", MINT),
    "waiting": ("待确认", AMBER),
    "failed": ("未完成", CORAL),
    "interrupted": ("已中断", AMBER),
}
TERMINAL = {"completed", "failed", "interrupted"}
BODY_SIZE = 14
BODY_WIDTH = 184
LINES_PER_PAGE = 5


@lru_cache(maxsize=20)
def _font(size, face="msyh.ttc"):
    return ImageFont.truetype(str(FONT_DIR / face), size * SCALE,
                              layout_engine=ImageFont.Layout.BASIC)


def _clean(text):
    """Keep readable link captions, filenames and code without Markdown fences."""
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"(?m)^[ \t]*[~\x60]{3,}[^\n]*$", "", s)
    s = re.sub(r"(?m)^[ \t]*(?:#{1,6}|>)[ \t]+", "", s)
    s = re.sub(r"(?m)^[ \t]*[-*+][ \t]+", "• ", s)
    s = re.sub(r"(?m)^[ \t|:]*-{3,}[-|: \t]*$", "", s)
    s = re.sub(r"!?\[([^\]\n]*)\]\((?:<[^>\n]+>|[^()\n]|\([^()\n]*\))*\)", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\x60+([^\x60\n]+)\x60+", r"\1", s)
    s = re.sub(r"[\x00-\x09\x0b-\x1f\x7f]", " ", s)
    return "\n".join(line.strip() for line in s.splitlines() if line.strip())


def _title(task):
    return " ".join(_clean(task.get("title")).split()) or "未命名任务"


def _clip(text, size, limit, face="msyh.ttc"):
    font = _font(size, face)
    # Bound the prefix measured when a chat has a prompt instead of a short name.
    prefix = text[:64]
    if len(prefix) == len(text) and font.getlength(prefix) <= limit * SCALE:
        return prefix
    lo, hi = 0, len(prefix)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.getlength(prefix[:mid] + "…") <= limit * SCALE:
            lo = mid
        else:
            hi = mid - 1
    return prefix[:lo].rstrip() + "…"


def _wrap(text, size=BODY_SIZE, width=BODY_WIDTH):
    """Measure whole words when possible, breaking long tokens by glyph."""
    font = _font(size)
    limit = width * SCALE
    lengths = {}
    for paragraph in text.splitlines():
        line, used = "", 0
        for token in re.findall(r"[a-zA-Z0-9_]+|.", paragraph):
            for char in token:
                if char not in lengths:
                    lengths[char] = font.getlength(char)
            if 1 < len(token) <= 32 and line:
                token_w = sum(lengths[ch] for ch in token)
                if used + token_w > limit >= token_w:
                    yield line.rstrip()
                    line, used = "", 0
            for ch in token:
                if not line and ch.isspace():
                    continue
                if line and used + lengths[ch] > limit:
                    # Keep Chinese punctuation with its preceding character.
                    if ch in "，。！？；：、）》」】,.!?" and len(line) > 1:
                        yield line[:-1].rstrip()
                        line, used = line[-1], lengths[line[-1]]
                    else:
                        yield line.rstrip()
                        line, used = "", 0
                    if ch.isspace():
                        continue
                line += ch
                used += lengths[ch]
        if line.strip():
            yield line.rstrip()


def _heading(task):
    return _clip(_title(task), 16, 154, "msyhbd.ttc")


def paginate(task, text):
    """Return nonempty pages with explicit line breaks. Page indices start at 0."""
    body = _clean(text)
    title = _title(task)
    if not body:
        body = {"running": "正在运行，等待新的进展。", "waiting": "请在电脑上确认。"}.get(
            task.get("status"), "本轮没有文字结果。")
    if _heading(task) != title:
        body = title + "\n" + body
    lines = list(_wrap(body))
    return ["\n".join(lines[i:i + LINES_PER_PAGE])
            for i in range(0, len(lines), LINES_PER_PAGE)]


def _points(*args):
    return tuple(round(v * SCALE) for v in args)


class _Screen:
    def __init__(self):
        self.image = Image.new("RGB", (SIZE * SCALE, SIZE * SCALE), BG)
        self.d = ImageDraw.Draw(self.image)

    def frame(self):
        return self.image.resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    def line(self, *xy, color=LINE, width=1):
        self.d.line(_points(*xy), fill=color, width=round(width * SCALE), joint="curve")

    def text(self, x, y, text, size, color=WHITE, *, left=False, face="msyh.ttc"):
        font = _font(size, face)
        bounds = font.getbbox(text)
        px = round(x * SCALE) - (bounds[0] if left else (bounds[0] + bounds[2]) // 2)
        py = round(y * SCALE) - (bounds[1] + bounds[3]) // 2
        self.d.text((px, py), text, font=font, fill=color)

    def wifi(self, x, y, color=MINT):
        for r in (5, 8):
            self.d.arc(_points(x-r, y-r, x+r, y+r), 222, 318,
                       fill=color, width=3)
        self.d.ellipse(_points(x-1.2, y-2, x+1.2, y+.4), fill=color)

    def mark(self, x, y, status):
        color = STATUS.get(status, ("未知", MUTED))[1]
        if status == "running":
            for i in range(8):
                dx, dy = cos(pi * i / 4), sin(pi * i / 4)
                self.line(x+dx*3.1, y+dy*3.1, x+dx*6.5, y+dy*6.5,
                          color=BLUE if i not in (0, 1) else DIM, width=1.5)
            return
        self.d.ellipse(_points(x-6, y-6, x+6, y+6), outline=color, width=3)
        if status == "completed":
            self.line(x-3, y, x-1, y+2, x+3, y-2, color=color, width=1.5)
        elif status == "waiting":
            self.line(x, y-3, x, y, x+2.5, y+1.5, color=color, width=1.5)
        else:
            self.line(x-2.5, y-2.5, x+2.5, y+2.5, color=color, width=1.5)
            self.line(x-2.5, y+2.5, x+2.5, y-2.5, color=color, width=1.5)

    def arrows(self, page, count, x, y):
        for left in (True, False):
            enabled = page > 0 if left else page + 1 < count
            mid = x if left else SIZE - x
            side = 1 if left else -1
            self.line(mid+side*2.5, y-4.5, mid-side*2, y, mid+side*2.5, y+4.5,
                      color=MUTED if enabled else DIM, width=2)


def render_list(tasks, page=0):
    """Draw the three rows in the given order, but count active tasks across pages."""
    view = _Screen()
    total_pages = max(1, (len(tasks) + 2) // 3)
    page = min(max(page, 0), total_pages - 1)
    view.text(109, 26, "C O D E X", 12, MUTED, face="consolab.ttf")
    view.wifi(151, 30)
    number = str(sum(t["status"] == "running" for t in tasks))
    size = 41 if len(number) <= 3 else 31
    num_width = _font(size, "segoeuib.ttf").getlength(number) / SCALE
    view.text(91, 58, number, size, face="segoeuib.ttf")
    view.text(121 + num_width/2, 58, "运行中", 16, BLUE)
    view.line(33, 85, 207, 85)
    for idx, task in enumerate(tasks[page*3:page*3+3]):
        status = task["status"]
        name, color = STATUS.get(status, ("未知", MUTED))
        y = 104 + idx * 36
        if idx:
            view.line(33, y-18, 207, y-18)
        view.mark(35, y, status)
        view.text(48, y, _clip(_title(task), 14, 115), 14, left=True)
        view.text(187, y, name, 12, color)
    if not tasks:
        view.mark(120, 121, "completed")
        view.text(120, 151, "暂无待看任务", 15, MUTED)
    if total_pages > 1:
        view.arrows(page, total_pages, 80, 211)
        view.text(120, 211, f"{page+1} / {total_pages}", 12, MUTED)
    return view.frame()


def render_detail(task, pages, page=0):
    """Draw one page from paginate(). The bottom center always returns to the list."""
    view = _Screen()
    status = task["status"]
    label, color = STATUS.get(status, ("未知", MUTED))
    view.mark(95, 28, status)
    view.text(130, 28, label, 13, color)
    view.text(120, 53, _heading(task), 16, face="msyhbd.ttc")
    view.line(29, 69, 211, 69)
    page = min(max(0, page), len(pages)-1) if pages else 0
    lines = pages[page].splitlines() if pages else ["暂无内容"]
    for idx, line in enumerate(lines):
        view.text(28, 117 + (idx - (len(lines)-1)/2)*18, line, BODY_SIZE, left=True)
    view.line(30, 165, 210, 165)
    stamp = str(task.get("time") or "")
    if len(pages) > 1:
        stamp = f"{stamp}   {page + 1} / {len(pages)}".strip()
        view.arrows(page, len(pages), 64, 199)
    view.text(120, 176, stamp, 11, MUTED)
    view.d.rounded_rectangle(_points(79, 186, 161, 214), radius=14*SCALE, fill="#13312d")
    view.text(120, 200, "已读返回" if status in TERMINAL else "返回列表",
              14, MINT, face="msyhbd.ttc")
    return view.frame()


def render_message(title, subtitle):
    """Render a short device status with no fabricated count while offline."""
    view = _Screen()
    view.text(109, 42, "C O D E X", 12, MUTED, face="consolab.ttf")
    view.wifi(151, 46, AMBER)
    view.text(120, 85, _clip(str(title), 20, 196, "msyhbd.ttc"), 20, face="msyhbd.ttc")
    view.line(53, 110, 187, 110)
    lines = list(_wrap(_clean(subtitle), 14, 172))
    if len(lines) > 4:
        lines = lines[:3] + [_clip("".join(lines[3:]), 14, 146)]
    for idx, line in enumerate(lines):
        view.text(120, 152 + (idx - (len(lines)-1)/2)*19, line, 14, MUTED)
    return view.frame()
