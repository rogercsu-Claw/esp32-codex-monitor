"""Regenerate docs/preview.png on Windows with Pillow and synthetic task data."""
from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
import display  # noqa: E402


def examples():
    tasks = [
        {"title": "导出课程讲义", "status": "completed", "time": "20:36"},
        {"title": "剪辑演示视频", "status": "running", "time": "20:31"},
        {"title": "整理会议纪要", "status": "running", "time": "20:33"},
        {"title": "编译圆屏固件", "status": "running", "time": "20:35"},
    ]
    result = (
        "已导出 18 页课程讲义。\n"
        "图表和中文字体检查通过，\n"
        "文件已保存到课程资料目录。"
    )
    pages = display.paginate(tasks[0], result)
    return (
        ("查看任务", display.render_list(tasks)),
        ("点开结果", display.render_detail(tasks[0], pages)),
        ("全部已读", display.render_list([])),
    )


def main():
    # Keep each 240 px image at native resolution in the README.
    canvas = Image.new("RGB", (942, 354), "#111b22")
    draw = ImageDraw.Draw(canvas)
    caption = ImageFont.truetype(str(display.FONT_DIR / "msyhbd.ttc"), 17)
    mask = Image.new("L", (960, 960))
    ImageDraw.Draw(mask).ellipse((0, 0, 959, 959), fill=255)
    mask = mask.resize((240, 240), Image.Resampling.LANCZOS)
    for index, (label, frame) in enumerate(examples()):
        cx, cy = 165 + 306 * index, 151
        for radius, color in ((127, "#475963"), (126, "#26343d"), (123, "#050b0f")):
            draw.ellipse((cx-radius, cy-radius, cx+radius-1, cy+radius-1), fill=color)
        canvas.paste(frame, (cx - 120, cy - 120), mask)
        draw.text((cx, 308), label, font=caption, fill="#c6d9de", anchor="mm")
    target = ROOT / "docs" / "preview.png"
    target.parent.mkdir(exist_ok=True)
    canvas.save(target, optimize=True)
    print(target)


if __name__ == "__main__":
    main()
