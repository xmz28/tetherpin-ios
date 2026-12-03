"""About, release history and portable update dialogs."""

import queue
import re
import shutil
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import app_updates as updates
from app_preferences import load_preferences, save_preferences
from author_links import LINKS, AuthorLink
from scroll_panel import ScrollPanel


def show_notes(parent, notes):
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True, pady=8)
    widget = tk.Text(frame, wrap="word", width=55, height=14, padx=10, pady=8)
    bar = ttk.Scrollbar(frame, command=widget.yview)
    bar.pack(side="right", fill="y")
    widget.pack(fill="both", expand=True)
    widget.configure(yscrollcommand=bar.set)
    widget.tag_configure("bold", font=("Microsoft YaHei UI", 10, "bold"))
    widget.tag_configure("code", font=("Consolas", 10))
    widget.tag_configure("link", foreground="#146550", underline=True)
    for line in (notes or "此版本暂无发布说明。").splitlines():
        heading = re.match(r"^#{1,6}\s+(.+)", line)
        if heading:
            line = heading[1]
        line = re.sub(r"^\s*[-*+]\s+", "  •  ", line)
        for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https://[^)]+\))", line):
            link = re.fullmatch(r"\[([^\]]+)\]\((https://[^)]+)\)", part)
            if link:
                tag = f"link-{widget.index('end-1c')}"
                widget.insert("end", link[1], ("link", tag))
                widget.tag_bind(tag, "<Button-1>", lambda _event, url=link[2]: webbrowser.open(url))
            elif part.startswith("**") and part.endswith("**"):
                widget.insert("end", part[2:-2], "bold")
            elif part.startswith("`") and part.endswith("`"):
                widget.insert("end", part[1:-1], "code")
            else:
                widget.insert("end", part, "bold" if heading else ())
        widget.insert("end", "\n")
    widget.configure(state="disabled")


class AboutPage(ScrollPanel):
    def __init__(self, parent, busy, quit_app):
        super().__init__(parent, fill_viewport=True, padding=24)
        self.root = self.winfo_toplevel()
        self.busy = busy
        self.quit_app = quit_app
        self.checking = False
        self.manual_check_requested = False
        self.pending = None
        self.finished = queue.SimpleQueue()
        self.build_content()
        self.root.after(150, self.poll)
        self.root.after(1800, self.auto_check)

    def dialog(self, title, parent=None):
        window = tk.Toplevel(parent or self.root)
        window.title(title)
        window.transient(parent or self.root)
        window.geometry("570x560")
        window.minsize(440, 440)
        window.bind("<Escape>", lambda _event: window.destroy())
        frame = ttk.Frame(window, padding=16, style="Shell.TFrame")
        frame.pack(fill="both", expand=True)
        header = ttk.Frame(frame, style="Shell.TFrame")
        header.pack(fill="x", pady=(0, 10))
        ttk.Label(header, text=title, style="Header.TLabel").pack(side="left")
        ttk.Button(header, text="完成", command=window.destroy).pack(side="right")
        return window, frame

    def build_content(self):
        body = ttk.Frame(self.body, style="Panel.TFrame")
        body.pack(anchor="nw")
        ttk.Label(body, text="TetherPin", style="Section.TLabel").pack(anchor="w")
        ttk.Label(body, text=f"版本 {updates.VERSION}（{updates.BUILD}）").pack(anchor="w")
        ttk.Separator(body).pack(fill="x", pady=10)
        ttk.Label(body, text="iPhone USB 定位、局域网文件传输和 AirPlay 屏幕镜像。",
                  wraplength=385).pack(anchor="w", pady=(0, 5))
        self.button(body, "使用说明", lambda: webbrowser.open(f"{updates.REPO}#readme"))
        self.button(body, "GitHub 项目", lambda: webbrowser.open(updates.REPO))
        for link in LINKS:
            AuthorLink(body, link[0].split(" · ")[0], *link[1:])
        ttk.Separator(body).pack(fill="x", pady=10)
        self.button(body, "检查更新", lambda: self.check(manual=True))
        self.button(body, "版本记录", self.history)
        self.button(body, "开源许可与第三方声明", self.licenses)
        ttk.Label(body, text="独立开发，未隶属于 Apple。",
                  style="Quiet.TLabel").pack(anchor="w", pady=(12, 0))

    @staticmethod
    def button(frame, text, action, *, primary=False):
        button = ttk.Button(frame, text=text, command=action,
                            style="Primary.TButton" if primary else "TButton")
        button.pack(fill="x", pady=(5, 0), ipady=3)
        return button

    def licenses(self):
        _window, frame = self.dialog("开源许可与第三方声明")
        show_notes(frame, "\n\n".join(
            (updates.BUNDLE / name).read_text(encoding="utf-8")
            for name in ("THIRD_PARTY_NOTICES.md", "LICENSE")
        ))

    def run(self, operation, callback):
        def work():
            try:
                outcome = (operation(), None)
            except Exception as error:
                outcome = (None, error)
            self.finished.put((callback, outcome))

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        while not self.finished.empty():
            callback, outcome = self.finished.get_nowait()
            callback(*outcome)
        self.root.after(150, self.poll)

    def auto_check(self):
        state = load_preferences()
        now = time.time()
        if self.pending and not self.interrupted():
            release, self.pending = self.pending, None
            if release.tag != state.get("ignored_update"):
                self.details(release, auto=True)
        last = state.get("last_update_check")
        snooze = state.get("snooze_update_until")
        last = last if type(last) in (int, float) else 0
        snooze = snooze if type(snooze) in (int, float) else 0
        if (not self.interrupted() and now >= snooze
                and (now - last >= updates.CHECK_INTERVAL or now < last)):
            self.check(manual=False)
        self.root.after(60_000, self.auto_check)

    def interrupted(self):
        return (self.busy() or self.root.state() not in ("normal", "zoomed")
                or self.root.focus_displayof() is None or self.root.grab_current() is not None)

    def check(self, *, manual):
        if manual:
            self.manual_check_requested = True
        if self.checking:
            return
        self.checking = True
        if not manual:
            save_preferences(last_update_check=time.time())

        def done(release, error):
            self.checking = False
            show_manually = self.manual_check_requested
            self.manual_check_requested = False
            if error:
                if show_manually:
                    messagebox.showerror("检查更新失败", str(error), parent=self.root)
                return
            if show_manually:
                self.details(release)
            elif (release.is_newer and release.can_download
                  and release.tag != load_preferences().get("ignored_update")):
                if self.interrupted():
                    self.pending = release
                else:
                    self.details(release, auto=True)

        self.run(updates.latest_release, done)

    def history(self):
        window, frame = self.dialog("版本记录")
        panel = ScrollPanel(frame, fill_viewport=True)
        panel.pack(fill="both", expand=True)
        status = ttk.Label(frame)
        status.pack(anchor="w", pady=6)
        page = 1

        def load():
            more.configure(state="disabled")
            status.configure(text="正在读取……")

            def done(result, error):
                nonlocal page
                if not window.winfo_exists():
                    return
                if error:
                    status.configure(text=f"读取失败：{error}", wraplength=470)
                    more.configure(text="重试", state="normal")
                    return
                releases, has_more = result
                for release in releases:
                    self.button(panel.body, release.title,
                                lambda entry=release: self.details(entry, parent=window, past=True))
                page += 1
                status.configure(text="" if releases else "没有更多记录。")
                more.configure(text="加载更多", state="normal" if has_more else "disabled")

            self.run(lambda: updates.release_history(page), done)

        more = self.button(frame, "加载更多", load)
        self.button(frame, "在 GitHub 查看发布记录",
                    lambda: webbrowser.open(f"{updates.REPO}/releases"))
        load()

    def details(self, release, *, auto=False, parent=None, past=False):
        window, frame = self.dialog("发现新版本" if auto else "版本详情", parent)
        current = updates.version_key(updates.VERSION)
        remote = updates.version_key(release.tag)
        status = ("历史版本" if past else "发现新版本" if remote > current else
                  "已是最新版" if remote == current else "当前版本高于公开版本")
        ttk.Label(frame, text=release.title, style="Section.TLabel").pack(anchor="w")
        ttk.Label(frame, text=f"{status}   ·   当前 {updates.VERSION}   ·   发布 {release.tag}",
                  style="Status.TLabel").pack(fill="x", pady=(5, 0))
        show_notes(frame, release.notes)
        actions = ttk.Frame(frame)
        actions.pack(fill="x")
        can_install = release.is_newer and getattr(sys, "frozen", False)
        if release.can_download:
            caption = "现在更新" if can_install else "保存 EXE"
            size = release.size / 1048576
            self.button(actions, f"{caption}（{size:.1f} MiB）",
                        lambda: self.download(window, release, can_install), primary=True)
        self.button(actions, "在 GitHub 查看原发布", lambda: webbrowser.open(release.url))
        if auto:
            def remind(**state):
                save_preferences(**state)
                window.destroy()

            self.button(actions, "下次再说",
                        lambda: remind(snooze_update_until=time.time() + updates.CHECK_INTERVAL))
            self.button(actions, "此版本不再提醒", lambda: remind(ignored_update=release.tag))

    def download(self, parent, release, install):
        if install and self.busy():
            messagebox.showinfo("更新", "请先结束定位、传输或投屏，再开始更新。", parent=parent)
            return
        destination = None
        if not install:
            destination = filedialog.asksaveasfilename(
                parent=parent, initialfile=f"TetherPin-{release.tag}.exe", defaultextension=".exe"
            )
            if not destination:
                return
            if Path(destination).resolve() == Path(sys.executable).resolve():
                messagebox.showerror("无法保存", "请选择另一个文件名。", parent=parent)
                return
        try:
            folder = updates.staging_folder()
        except OSError as error:
            messagebox.showerror("无法创建下载目录", str(error), parent=parent)
            return
        window = tk.Toplevel(parent)
        window.title("下载更新")
        window.transient(parent)
        window.grab_set()
        box = ttk.Frame(window, padding=18)
        box.pack(fill="both", expand=True)
        status = ttk.Label(box, text="正在下载并校验……")
        status.pack(anchor="w")
        bar = ttk.Progressbar(box, maximum=release.size, length=360)
        bar.pack(fill="x", pady=8)
        stopped = threading.Event()

        def cancel():
            stopped.set()
            status.configure(text="正在取消……")
            button.configure(state="disabled")

        button = self.button(box, "取消下载", cancel)
        window.protocol("WM_DELETE_WINDOW", cancel)
        window.bind("<Escape>", lambda _event: cancel())

        def progress(total):
            def display(value, _error):
                if bar.winfo_exists():
                    bar.configure(value=value)
                    if not stopped.is_set():
                        status.configure(text=f"正在下载并校验…… {value / release.size:.0%}")

            self.finished.put((display, (total, None)))

        def done(digest, error):
            attached = window.winfo_exists()
            if attached:
                window.destroy()
            handed_off = False
            try:
                if stopped.is_set() or not attached:
                    return
                if error:
                    raise error
                if install:
                    if self.busy():
                        raise ValueError("有任务正在运行，请结束任务后重试。")
                    updates.start_installer(folder, digest)
                    handed_off = True
                    self.quit_app()
                else:
                    updates.save_download(folder / updates.EXE, Path(destination))
                    messagebox.showinfo("下载完成", "SHA-256 校验通过，EXE 已保存。", parent=parent)
            except (OSError, ValueError) as failure:
                messagebox.showerror("更新失败", str(failure), parent=parent)
            finally:
                if not handed_off:
                    shutil.rmtree(folder, ignore_errors=True)

        self.run(lambda: updates.download(release, folder, progress, stopped), done)
