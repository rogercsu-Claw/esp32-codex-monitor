"""Collect the device's Wi-Fi settings locally. The installer consumes them once."""
import json
import sys
import tkinter as tk
from tkinter import ttk
from private import PENDING, save

def main():
    root = tk.Tk()
    root.title("Codex 圆屏 · 无线配网")
    root.resizable(False, False)
    root.configure(bg="#f7f9fa")
    root.option_add("*Font", ("Microsoft YaHei UI", 11))
    pane = tk.Frame(root, bg="#f7f9fa", padx=28, pady=22)
    pane.pack()
    def label(text, color="#253840", **options):
        obj = tk.Label(pane, bg="#f7f9fa", fg=color, text=text, anchor="w", **options)
        obj.pack(fill="x", pady=(4, 3))
        return obj
    label("连接圆屏的 Wi-Fi", font=("Microsoft YaHei UI", 16, "bold"))
    label("选择与电脑在同一局域网的 2.4 GHz 网络。", "#415963")
    label("网络名称")
    ssid = ttk.Entry(pane, width=41, font=("Segoe UI", 12))
    ssid.insert(0, sys.argv[1] if len(sys.argv) > 1 else "")
    ssid.pack(fill="x", ipady=4, pady=(0,6))
    label("Wi-Fi 密码")
    pwd = ttk.Entry(pane, show="●", width=41, font=("Segoe UI", 12))
    pwd.pack(fill="x", ipady=4)
    status = label("仅用于这块圆屏配网，无需发到聊天中。", "#415963", font=("Microsoft YaHei UI", 10))
    def submit(*_):
        name, password = ssid.get(), pwd.get()
        if not 1 <= len(name.encode()) <= 32 or not 8 <= len(password.encode()) <= 63:
            status.config(text="请核对网络名称和密码长度。", fg="#b34629")
            return
        save(PENDING, json.dumps([name,password],ensure_ascii=False).encode())
        pwd.delete(0, "end")
        root.destroy()
    button = tk.Button(pane, text="提交给圆屏安装程序", command=submit, relief="flat",
                       fg="#ffffff", bg="#006f60", activebackground="#005f55",
                       activeforeground="#ffffff", padx=18, pady=9)
    button.pack(fill="x", pady=(13,0))
    root.bind("<Return>", submit)
    root.update_idletasks()
    root.geometry("+%d+%d" % ((root.winfo_screenwidth()-root.winfo_width())//2,
                               (root.winfo_screenheight()-root.winfo_height())//2))
    root.attributes("-topmost", True)
    root.after(1000, lambda: root.attributes("-topmost", False))
    pwd.focus_set()
    root.mainloop()

if __name__ == "__main__":
    main()
