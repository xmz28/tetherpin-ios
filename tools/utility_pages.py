"""Desktop pages for LAN transfers and separately installed tools."""
import os
import queue
import socket
import sqlite3
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
import winreg
from http.client import HTTPException
from pathlib import Path
from time import monotonic
from tkinter import filedialog, font, messagebox, simpledialog, ttk
from zipfile import BadZipFile

import pythoncom
import pywintypes
import qrcode
from airplay_runtime import download_runtime, find_runtime, mirror_window_state, runtime_path
from app_preferences import preferences_path
from lan_inbox import Inbox
from lan_transfer import TRANSFER_PORT, TransferSession, local_address, share_kind
from PIL import ImageTk
from scroll_panel import ScrollPanel
from tkinterdnd2 import DND_FILES
from windows_share import SHARE_NAME, configure_share, share_account, share_enabled

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "TetherPin LAN Inbox"


class TransferPage(ScrollPanel):
    def __init__(self, parent, receive_folder=None):
        super().__init__(parent, fill_viewport=True, padding=24)
        body = self.body
        self.session = None
        self.image = None
        self.smb_folder = Path.home() / "Downloads" / SHARE_NAME
        self.folder = self.smb_folder
        if isinstance(receive_folder, str):
            saved_folder = Path(receive_folder)
            if saved_folder.is_absolute() and saved_folder.is_dir():
                self.folder = saved_folder
        self.smb_result = queue.SimpleQueue()
        self.smb_busy = False
        self.smb_status = tk.StringVar()
        self.status = tk.StringVar(value="让手机和电脑接入同一局域网。")
        self.link = tk.StringVar()
        self.directory = tk.StringVar(value=str(self.folder))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(5, weight=1)

        ttk.Label(body, text="局域网收件箱", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            body, text="扫码或输入密码加入收件箱。临时投递链接可以直接上传文件。",
            style="Quiet.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.placeholder = self.qr_image("TetherPin offline", color="#b2bfd3")
        self.qr = ttk.Label(body, image=self.placeholder)
        self.qr.grid(row=2, column=0, rowspan=3, padx=(0, 22), pady=8, sticky="nw")
        ttk.Label(body, textvariable=self.status, style="Status.TLabel", wraplength=420).grid(
            row=2, column=1, sticky="ew", pady=(8, 6)
        )
        ttk.Entry(body, textvariable=self.link, state="readonly").grid(
            row=3, column=1, sticky="ew", pady=(0, 8)
        )
        actions = ttk.Frame(body, style="Panel.TFrame")
        actions.grid(row=4, column=1, sticky="nw")
        self.start_button = ttk.Button(actions, text="开启收件箱", style="Primary.TButton",
                                       command=self.toggle)
        self.start_button.pack(side="left")
        self.copy_button = ttk.Button(
            actions, text="复制邀请", state="disabled", command=self.copy_link
        )
        self.copy_button.pack(side="left", padx=(8, 0))
        self.open_room_button = ttk.Button(
            actions, text="打开网页", state="disabled", command=self.open_room
        )
        self.open_room_button.pack(side="left", padx=(8, 0))
        room_options = ttk.Frame(body, style="Panel.TFrame")
        room_options.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.autostart = tk.BooleanVar(value=self.get_autostart())
        ttk.Checkbutton(
            room_options, text="Windows 登录后自动开启收件箱", variable=self.autostart,
            command=self.set_autostart,
        ).pack(side="left")
        self.reset_button = ttk.Button(
            room_options, text="重置设备配对", state="disabled", command=self.reset_pairing,
        )
        self.reset_button.pack(side="right")
        ttk.Button(room_options, text="访问密码…", command=self.edit_password).pack(
            side="right", padx=(0, 8)
        )
        self.drop_button = ttk.Button(
            actions, text="复制投递链接", state="disabled", command=self.copy_drop_link
        )
        self.drop_button.pack(side="left", padx=(8, 0))
        listing = ttk.Frame(body, style="Panel.TFrame")
        listing.grid(row=5, column=0, columnspan=2, sticky="nsew", pady=(12, 0))
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(1, weight=1)
        tree_style = ttk.Style(self)
        tree_font = font.Font(root=self, font=tree_style.lookup("Treeview", "font"))
        tree_style.configure("Transfer.Treeview", rowheight=tree_font.metrics("linespace") + 6)
        self.listing = ttk.Treeview(
            listing, columns=("kind",), show="tree headings", height=3, style="Transfer.Treeview"
        )
        self.listing.heading("#0", text="正在共享")
        self.listing.heading("kind", text="类型")
        self.listing.column("kind", width=90, stretch=False)
        self.listing.grid(row=1, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(listing, command=self.listing.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.listing.configure(yscrollcommand=scroll.set)
        self.listing.drop_target_register(DND_FILES)
        self.listing.dnd_bind("<<Drop>>", self.drop)
        self.empty_list = ttk.Label(listing, style="Quiet.TLabel")
        self.empty_list.drop_target_register(DND_FILES)
        self.empty_list.dnd_bind("<<Drop>>", self.drop)
        toolbar = ttk.Frame(listing, style="Panel.TFrame")
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        self.add_button = ttk.Menubutton(toolbar, text="添加共享", state="disabled")
        share_menu = tk.Menu(self.add_button, tearoff=False)
        share_menu.add_command(label="选择文件…", command=self.offer)
        share_menu.add_command(label="选择文件夹…", command=self.share_folder)
        self.add_button.configure(menu=share_menu)
        self.add_button.pack(side="left")
        self.remove_button = ttk.Button(
            toolbar, text="取消共享所选", state="disabled", command=self.remove_shared
        )
        self.remove_button.pack(side="left", padx=(8, 0))
        self.share_feedback = tk.StringVar()
        ttk.Label(toolbar, textvariable=self.share_feedback, style="Quiet.TLabel").pack(
            side="left", padx=(8, 0)
        )
        self.refresh_listing()
        self.listing.bind("<<TreeviewSelect>>", self.update_remove)
        destination = ttk.Frame(body, style="Panel.TFrame")
        destination.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.folder_button = ttk.Button(destination, text="更改接收目录", command=self.choose_folder)
        self.folder_button.pack(side="left")
        ttk.Button(destination, text="打开目录", command=self.open_folder).pack(side="left", padx=8)
        ttk.Label(destination, textvariable=self.directory, style="Quiet.TLabel").pack(side="left")
        ttk.Separator(body).grid(row=8, column=0, columnspan=2, sticky="ew", pady=10)
        smb = ttk.Frame(body, style="Panel.TFrame")
        smb.grid(row=9, column=0, columnspan=2, sticky="ew")
        ttk.Label(smb, text="方案 2 · Windows 文件共享（长期使用）", style="Section.TLabel").pack(
            anchor="w"
        )
        ttk.Label(
            smb,
            text="首次开启后可与网页传输同时使用。电脑保持开机，退出 TetherPin 仍可读写共享目录。",
            style="Quiet.TLabel",
        ).pack(anchor="w", pady=(4, 2))
        ttk.Label(
            smb,
            text=f"iPhone「文件」→ 连接服务器 → 注册用户 → 打开「{SHARE_NAME}」。",
            style="Quiet.TLabel",
        ).pack(anchor="w")
        try:
            account = share_account()
            smb_login = f"用户名：{account}   ·   密码：Windows 账号密码（不用 PIN）"
        except pywintypes.error:
            smb_login = "使用完整 Windows 用户名及账号密码登录。"
        ttk.Label(smb, text=smb_login, style="Quiet.TLabel").pack(anchor="w", pady=(4, 0))
        buttons = ttk.Frame(smb, style="Panel.TFrame")
        buttons.pack(fill="x", pady=(6, 0))
        self.smb_enable = ttk.Button(
            buttons, text="开启 Windows 共享", command=lambda: self.set_smb(True)
        )
        self.smb_copy = ttk.Button(buttons, text="复制服务器地址", command=self.copy_smb)
        self.smb_options = ttk.Menubutton(buttons, text="更多")
        smb_menu = tk.Menu(self.smb_options, tearoff=False)
        smb_menu.add_command(label="复制 IP 地址", command=lambda: self.copy_smb(use_ip=True))
        smb_menu.add_command(label="关闭 Windows 共享", command=lambda: self.set_smb(False))
        self.smb_options.configure(menu=smb_menu)
        ttk.Label(smb, textvariable=self.smb_status, style="Quiet.TLabel", wraplength=600).pack(
            anchor="w", pady=(6, 0)
        )
        self.refresh_smb()
        self.after(500, self.update_status)

    def qr_image(self, value, color="black"):
        qr = qrcode.QRCode(box_size=3, border=4)
        qr.add_data(value)
        qr.make(fit=True)
        image = qr.make_image(fill_color=color, back_color="white").get_image().convert("RGB")
        return ImageTk.PhotoImage(image, master=self)

    def toggle(self):
        if self.session is not None:
            self.stop()
        else:
            self.start()

    def start(self):
        if self.session is not None:
            return
        try:
            self.session = TransferSession(
                self.folder, local_address(), inbox_path=preferences_path().with_name("inbox.sqlite3"),
            )
        except OSError as error:
            if error.errno in (98, 10013, 10048) or getattr(error, "winerror", None) in (10013, 10048):
                self.status.set(f"无法监听端口 {TRANSFER_PORT}。请关闭旧版传输窗口后重试。")
            else:
                self.status.set(f"启动失败。请检查局域网和接收目录。{error}")
            return
        except sqlite3.Error:
            self.status.set("无法打开本机收件箱数据库。")
            return
        self.update_invite()
        self.start_button.configure(text="停止收件箱")
        self.open_room_button.configure(state="normal")
        self.reset_button.configure(state="normal")
        self.drop_button.configure(state="normal")
        self.add_button.configure(state="normal")
        self.share_feedback.set("")
        self.refresh_listing()
        self.copy_button.configure(state="normal")
        self.update_summary()

    def update_invite(self):
        self.link.set(self.session.url)
        self.image = self.qr_image(self.session.invite_url, color="#19263e")
        self.qr.configure(image=self.image)

    def edit_password(self):
        try:
            inbox = self.session.inbox if self.session else Inbox(
                preferences_path().with_name("inbox.sqlite3")
            )
            configured = inbox.password_enabled()
            prompt = "输入新密码。留空并确认可关闭密码入口。" if configured else "为收件箱设置密码。"
            password = simpledialog.askstring("收件箱访问密码", prompt, show="●", parent=self)
            if password is None or (not password and not configured):
                return
            if not password and not messagebox.askyesno(
                "关闭密码入口", "关闭密码登录？已配对设备仍可直接打开收件箱。", parent=self,
            ):
                return
            if self.session:
                self.session.set_password(password)
            else:
                inbox.set_password(password)
        except (OSError, sqlite3.Error, ValueError) as error:
            messagebox.showerror("无法保存密码", str(error), parent=self)
            return
        message = "密码已保存。打开收件箱网址即可输入密码加入。" if password else "密码入口已关闭，可继续扫码配对。"
        messagebox.showinfo("收件箱访问密码", message, parent=self)

    def copy_drop_link(self):
        if self.session:
            self.clipboard_clear()
            self.clipboard_append(self.session.drop_url)
            self.drop_button.configure(text="已复制")
            self.after(1200, lambda: self.drop_button.configure(text="复制投递链接"))

    def reset_pairing(self):
        if self.session is None or not messagebox.askyesno(
            "重置设备配对", "让已配对的设备重新扫码？本机历史和附件会保留。", parent=self,
        ):
            return
        try:
            self.session.reset_pairing()
        except sqlite3.Error:
            self.status.set("无法更新设备配对，请稍后重试。")
            return
        self.update_invite()
        self.status.set("邀请已更新，设备可重新扫码配对。")

    def open_room(self):
        if self.session:
            webbrowser.open(self.session.invite_url)

    @staticmethod
    def get_autostart():
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
                winreg.QueryValueEx(key, AUTOSTART_NAME)
            return True
        except OSError:
            return False

    def set_autostart(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as key:
                if self.autostart.get():
                    args = [sys.executable]
                    if not getattr(sys, "frozen", False):
                        args.append(str(Path(sys.argv[0]).resolve()))
                    command = subprocess.list2cmdline([*args, "--lan-host"])
                    if len(command) > 260:
                        raise ValueError("请把 TetherPin 放到路径较短的目录。")
                    winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, command)
                else:
                    try:
                        winreg.DeleteValue(key, AUTOSTART_NAME)
                    except FileNotFoundError:
                        pass
        except (OSError, ValueError) as error:
            self.autostart.set(self.get_autostart())
            messagebox.showerror("无法更新自启动", str(error), parent=self)

    def start_on_login(self, remaining=6):
        self.start()
        if self.session is None and remaining:
            self.after(3000, self.start_on_login, remaining - 1)

    def stop(self):
        if self.session is None:
            return
        self.session.close()
        self.session = None
        self.link.set("")
        self.qr.configure(image=self.placeholder)
        self.image = None
        self.start_button.configure(text="开启收件箱")
        self.open_room_button.configure(state="disabled")
        self.reset_button.configure(state="disabled")
        self.drop_button.configure(state="disabled")
        self.add_button.configure(state="disabled")
        self.share_feedback.set("")
        self.refresh_listing()
        self.copy_button.configure(state="disabled")
        self.status.set("传输已停止。")

    def offer(self):
        self.share(filedialog.askopenfilenames(parent=self, title="选择要共享的文件"))

    def share_folder(self):
        folder = filedialog.askdirectory(parent=self, mustexist=True, title="选择要共享的文件夹")
        if folder:
            self.share((folder,))

    def drop(self, event):
        return "copy" if self.share(self.tk.splitlist(event.data)) else "refuse_drop"

    def share(self, paths):
        if not paths or self.session is None:
            return False
        added = self.session.offer(paths)
        self.refresh_listing(added)
        self.update_summary()
        self.share_feedback.set(f"已共享 {len(added)} 项" if added else "没有可添加的新项目")
        return bool(added)

    def refresh_listing(self, added=()):
        selection = self.listing.selection()
        self.listing.delete(*self.listing.get_children())
        shared = self.session.shared_paths() if self.session else {}
        added_keys = []
        for key, path in shared.items():
            kind = "文件夹" if share_kind(path) == "folder" else "文件"
            self.listing.insert("", "end", iid=key, text=path.name or str(path), values=(kind,))
            if path in added:
                added_keys.append(key)
        if shared:
            self.empty_list.place_forget()
        else:
            self.empty_list.configure(
                text="拖入文件或文件夹" if self.session else "开始传输后可添加共享"
            )
            self.empty_list.place(in_=self.listing, relx=0.5, rely=0.62, anchor="center")
        selected = added_keys or [key for key in selection if key in shared]
        if selected:
            self.listing.selection_set(selected)
            self.listing.focus(selected[-1])
            self.listing.see(selected[-1])
        self.update_remove()

    def update_remove(self, _event=None):
        self.remove_button.configure(state="normal" if self.listing.selection() else "disabled")

    def remove_shared(self):
        if self.session:
            self.session.remove(self.listing.selection())
            self.share_feedback.set("已取消共享")
            self.refresh_listing()
            self.update_summary()

    def copy_link(self):
        self.clipboard_clear()
        self.clipboard_append(self.session.invite_url)
        self.copy_button.configure(text="已复制")
        self.after(1200, lambda: self.copy_button.configure(text="复制邀请"))

    def choose_folder(self):
        path = filedialog.askdirectory(parent=self, mustexist=True, initialdir=self.folder)
        if not path:
            return
        folder = Path(path)
        try:
            if self.session:
                self.session.set_folder(folder)
        except OSError as error:
            messagebox.showerror("无法更改接收目录", str(error), parent=self)
            return
        self.folder = folder
        self.directory.set(str(folder))

    def open_folder(self):
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            os.startfile(self.folder)
        except OSError as error:
            messagebox.showerror("无法打开目录", str(error), parent=self)

    def smb_address(self, *, use_ip=False):
        host = local_address() if use_ip else socket.gethostname()
        return f"smb://{host}"

    def copy_smb(self, *, use_ip=False):
        try:
            address = self.smb_address(use_ip=use_ip)
        except OSError as error:
            self.smb_status.set(f"无法获取局域网地址。{error}")
            return
        self.clipboard_clear()
        self.clipboard_append(address)
        self.smb_status.set(f"已复制 {address}")

    def refresh_smb(self):
        if not self.smb_busy:
            self.show_smb_state(share_enabled())

    def show_smb_state(self, enabled):
        for button in (self.smb_enable, self.smb_copy, self.smb_options):
            button.configure(state="normal")
            button.pack_forget()
        if enabled:
            self.smb_copy.pack(side="left")
            self.smb_options.pack(side="left", padx=(8, 0))
            self.smb_status.set(f"共享已开启 · {self.smb_address()}")
        else:
            self.smb_enable.pack(side="left")
            self.smb_status.set("未开启" if enabled is False else "无法读取共享状态")

    def set_smb(self, enable):
        self.smb_busy = True
        for button in (self.smb_enable, self.smb_copy, self.smb_options):
            button.configure(state="disabled")
        self.smb_status.set("正在等待 Windows 管理员确认…")
        threading.Thread(target=self.configure_smb, args=(enable,), daemon=True).start()
        self.after(150, self.poll_smb)

    def configure_smb(self, enable):
        pythoncom.CoInitialize()
        try:
            result = configure_share(self.smb_folder, enable)
        except (OSError, pywintypes.error) as error:
            result = 1223 if getattr(error, "winerror", None) == 1223 else error
        finally:
            pythoncom.CoUninitialize()
        self.smb_result.put((enable, result))

    def poll_smb(self):
        try:
            enable, result = self.smb_result.get_nowait()
        except queue.Empty:
            self.after(150, self.poll_smb)
            return
        self.smb_busy = False
        self.show_smb_state(enable if result == 0 else share_enabled())
        if result == 0:
            return
        if result == 12:
            self.smb_status.set("同名共享或规则冲突，或目录被重定向。")
        elif result == 1223:
            self.smb_status.set("已取消 Windows 管理员授权。")
        else:
            self.smb_status.set(f"Windows SMB 配置失败（{result}）。")

    def update_status(self):
        if self.session:
            self.update_summary()
        self.after(500, self.update_status)

    def update_summary(self):
        with self.session.lock:
            received = self.session.received_count
            offered = len(self.session.offered)
        self.status.set(f"同一局域网可扫码配对 · 本次接收 {received} 个文件 · 共享 {offered} 项")


class AirPlayPage(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, padding=24, style="Panel.TFrame")
        self.process = None
        self.mirror_visible = False
        self.launch_time = 0
        self.executable = None
        self.preparing = False
        self.results = queue.SimpleQueue()
        self.status = tk.StringVar()
        self.directory = tk.StringVar()

        ttk.Label(self, text="AirPlay 屏幕镜像", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            self,
            text="启动接收器后，在同一局域网的 iPhone 控制中心打开「屏幕镜像」。",
            style="Quiet.TLabel",
            wraplength=620,
        ).pack(anchor="w", pady=(10, 18))
        self.actions = ttk.Frame(self, style="Panel.TFrame")
        self.actions.pack(anchor="w")
        self.primary = ttk.Button(self.actions, style="Primary.TButton", command=self.activate)
        self.primary.pack(side="left")
        self.open_button = ttk.Button(self.actions, text="打开组件目录", command=self.open_directory)
        ttk.Label(self, textvariable=self.status, style="Status.TLabel", wraplength=620).pack(
            fill="x", pady=(18, 0)
        )
        ttk.Label(self, textvariable=self.directory, style="Quiet.TLabel", wraplength=620).pack(
            anchor="w", pady=(8, 0)
        )
        self.refresh()

    def refresh(self):
        if self.preparing or self.process is not None:
            return
        executable = find_runtime()
        changed = executable != self.executable
        self.executable = executable
        if not self.status.get() or changed:
            self.status.set(
                "接收器已就绪。" if executable else "首次使用请下载接收器（约 95 MiB），完成后即可启动。"
            )
        self.directory.set(str(executable.parent if executable else runtime_path().parent.parent.parent))
        self.primary.configure(
            text="启动" if executable else "下载",
            state="normal",
        )
        if executable:
            self.open_button.pack(side="left", padx=(8, 0))
        else:
            self.open_button.pack_forget()

    def activate(self):
        if self.process is not None:
            self.stop()
            return
        self.refresh()
        if self.executable is None:
            self.preparing = True
            self.status.set("正在下载 AirPlay 接收组件…")
            self.primary.configure(text="下载中", state="disabled")
            threading.Thread(target=self.prepare, daemon=True).start()
            self.after(100, self.poll_prepare)
            return
        try:
            self.process = subprocess.Popen([str(self.executable)], cwd=self.executable.parent)
        except OSError as error:
            self.status.set(f"启动失败。{error}")
            return
        self.mirror_visible = False
        self.launch_time = monotonic()
        self.primary.configure(text="停止")
        self.status.set("正在启动接收器…")
        self.after(500, self.poll, self.process)

    def open_directory(self):
        if self.executable is not None:
            try:
                os.startfile(self.executable.parent)
            except OSError as error:
                self.status.set(f"无法打开组件目录。{error}")

    def prepare(self):
        try:
            result = download_runtime(
                lambda received, total: self.results.put(("progress", (received, total)))
            )
            self.results.put(("ready", result))
        except (OSError, ValueError, BadZipFile, HTTPException) as error:
            self.results.put(("error", error))

    def poll_prepare(self):
        try:
            while True:
                kind, value = self.results.get_nowait()
                if kind != "progress":
                    break
                received, total = value
                percent = min(100, received * 100 // total)
                self.status.set(f"正在下载 AirPlay 接收组件… {percent}% · {received / 1048576:.1f} MiB")
        except queue.Empty:
            self.after(100, self.poll_prepare)
            return
        self.preparing = False
        self.refresh()
        if kind == "error":
            self.status.set(f"下载失败。{value}")
        else:
            self.status.set("下载完成，点击「启动」开启接收器。")

    def poll(self, process):
        if process is not self.process:
            return
        if process.poll() is None:
            visible = mirror_window_state(process.pid)
            if self.primary.cget("state") != "disabled":
                if visible and self.mirror_visible:
                    self.status.set("镜像中")
                elif visible is False:
                    self.status.set("等待 iPhone 连接 · 请打开控制中心的「屏幕镜像」。")
                elif visible is None:
                    waiting = monotonic() - self.launch_time < 5
                    self.status.set(
                        "正在启动接收器…" if waiting
                        else "接收器尚未就绪 · 请检查系统托盘里的 AirPlay 状态。"
                    )
            self.mirror_visible = bool(visible)
            self.after(500, self.poll, process)
        else:
            self.process = None
            self.refresh()
            self.status.set("接收器已退出。")

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            try:
                self.process.terminate()
                self.primary.configure(state="disabled")
                self.status.set("正在停止接收器…")
            except OSError as error:
                self.status.set(f"结束失败。{error}")
