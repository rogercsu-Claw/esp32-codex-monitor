"""Desktop-only checks, using artificial task titles and results."""
import unittest

from PIL import Image, ImageChops, ImageDraw

import display


def task(name, status="completed"):
    return dict(title=name, status=status, time="20:36")


class DisplayTests(unittest.TestCase):
    def assert_round(self, frame):
        self.assertEqual(frame.mode, "RGB")
        self.assertEqual(frame.size, (240, 240))
        mask = Image.new("L", frame.size, 255)
        ImageDraw.Draw(mask).ellipse((3, 3, 236, 236), fill=0)
        diff = ImageChops.difference(frame, Image.new("RGB", frame.size, display.BG))
        # Leave a few levels for the antialiasing halo after scaling.
        self.assertLess(ImageChops.multiply(mask, diff.convert("L")).getextrema()[1], 12)

    def test_unread_rows_and_other_pages_do_not_distort_running_count(self):
        tasks = [task("查看上一轮"), task("等待确认", "waiting"), task("任务取消", "interrupted")]
        header = (45, 40, 195, 82)
        before = display.render_list(tasks)
        tasks.append(task("桌面端编译", "running"))
        first = display.render_list(tasks)
        last = display.render_list(tasks, 1)
        self.assertNotEqual(before.crop(header).tobytes(), first.crop(header).tobytes())
        self.assertEqual(first.crop(header).tobytes(), last.crop(header).tobytes())
        self.assertEqual(last.tobytes(), display.render_list(tasks, 9).tobytes())
        for screen in (before, first, last, display.render_list([])):
            self.assert_round(screen)

    def test_pages_preserve_long_titles_and_results(self):
        item = task("样机触摸屏上手指南的补充说明与下一步操作")
        body = "完成：编号为 " + "My_very_long_file_018" * 6 + ".txt 的文件已上传。" * 7
        text = "## 检查结果\n" + body + "\n[下载文件](https://example.org/file)"
        pages = display.paginate(item, text)
        self.assertGreater(len(pages), 1)
        expected = item["title"] + "检查结果" + body + "下载文件"
        self.assertEqual("".join("".join(pages).split()), "".join(expected.split()))
        for number, page in enumerate(pages):
            self.assertLessEqual(len(page.splitlines()), 5)
            for line in page.splitlines():
                self.assertLessEqual(display._font(14).getlength(line), 184 * display.SCALE + 1)
            self.assert_round(display.render_detail(item, pages, number))

    def test_no_results_and_reconnect(self):
        for status in ("running", "waiting", "failed", "interrupted", "completed"):
            item = task("重试这条任务", status)
            pages = display.paginate(item, "")
            self.assertTrue(pages[0])
            self.assert_round(display.render_detail(item, pages, 0))
        self.assert_round(display.render_message("等待 Wi-Fi", "请检查电脑和设备连接的无线网络"))


if __name__ == "__main__":
    unittest.main()
