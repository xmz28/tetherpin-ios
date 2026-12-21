"""Portable Windows frontend for the USB iAP2 location client."""
import asyncio
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from types import SimpleNamespace

import app_updates
from about_page import AboutPage
from app_preferences import load_preferences, save_preferences
from osm_map import MapPicker
from scroll_panel import ScrollPanel
from tkinterdnd2 import TkinterDnD
from utility_pages import AirPlayPage, TransferPage

from iap2_location_bridge_windows.auth import AuthenticationProvider
from iap2_location_bridge_windows.profile import coordinate, location_parameters

PRESETS = {
    "香港 · 九龙": (22.3193, 114.1694),
    "东京 · 东京站": (35.6812, 139.7671),
    "新加坡 · 滨海湾": (1.2834, 103.8607),
    "旧金山 · 市中心": (37.7749, -122.4194),
}
CUSTOM = "自定义坐标"
APPLE_DEVICES_ID = "9NP83LWLPZ9K"
APPLE_STORE_URI = f"ms-windows-store://pdp/?ProductId={APPLE_DEVICES_ID}"
RESTORE = "已停止。请拔下 USB，在苹果地图点「我的位置」确认已恢复。"
IDENTITY_VARS = (
    "IAP2_LOCATION_BRIDGE_WINDOWS_CERT_FILE",
    "IAP2_LOCATION_BRIDGE_WINDOWS_KEY_FILE",
)


class LocalAuthentication(AuthenticationProvider):
    def __init__(self):
        from local_mfi_v3_helper import LocalMfiV3

        self.helper = LocalMfiV3()

    async def request(self, operation, **fields):
        return self.helper.handle({"op": operation, **fields})

    async def close(self):
        pass


def prepare_identity(stopped, update):
    from import_diplay_identity import (
        APK_URL,
        ASSETS,
        MAX_APK_BYTES,
        IdentityImportError,
        default_identity_dir,
        read_identity,
        write_identity,
    )

    directory = default_identity_dir()
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        embedded = Path(bundle) / "bundled_identity"
        if embedded.is_dir():
            directory = embedded
    if not directory.exists():
        update("首次使用，正在下载配件认证材料…")
        with tempfile.TemporaryFile() as stream:
            request = urllib.request.Request(APK_URL, headers={"User-Agent": "iAP2-Location"})
            with urllib.request.urlopen(request, timeout=15) as response:
                if not response.geturl().startswith("https://"):
                    raise IdentityImportError("Insecure redirect")
                total = 0
                next_update = 1024 * 1024
                while not stopped.is_set():
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_APK_BYTES:
                        raise IdentityImportError("Download exceeds size limit")
                    stream.write(chunk)
                    if total >= next_update:
                        update(f"正在下载配件认证材料… {total // (1024 * 1024)} MB")
                        next_update += 1024 * 1024
            if stopped.is_set():
                return None
            identity = read_identity(stream)
            try:
                write_identity(identity, directory)
            except (OSError, IdentityImportError):
                if not all((directory / name).is_file() for name in ASSETS):
                    raise
    for variable, name in zip(IDENTITY_VARS, ASSETS):
        os.environ[variable] = str(directory / name)
    provider = LocalAuthentication()
    provider.helper.load()
    return provider


def open_apple_devices():
    os.startfile(r"shell:AppsFolder\AppleInc.AppleDevices_nzyj5cx40ttqa!App")


class LocationApp:
    def __init__(self, root):
        self.root = root
        self.location_save_job = None
        self.favorites = [None] * 3
        self.altitude = tk.StringVar(value="10.0")
        self.hdop = tk.StringVar(value="0.9")
        self.messages = queue.SimpleQueue()
        self.stopped = threading.Event()
        self.worker = None
        self.closing = False
        self.locating = False
        self.usb_driver = None
        self.device_probe_running = False
        self.usb_status = tk.StringVar(value="正在检查 Apple USB 支持…")
        self.place = tk.StringVar(value=next(iter(PRESETS)))
        self.latitude = tk.StringVar()
        self.longitude = tk.StringVar()
        self.status = tk.StringVar(value="请用 USB 连接 iPhone，解锁并信任这台电脑。")

        root.title("TetherPin · iPhone 工具")
        root.geometry("1080x650")
        root.minsize(820, 560)
        root.configure(bg="#f2f3f8")
        style = ttk.Style(root)
        style.theme_use("clam")
        font = ("Microsoft YaHei UI", 10)
        style.configure(".", font=font)
        style.configure("Shell.TFrame", background="#f2f3f8")
        style.configure("Panel.TFrame", background="#ffffff")
        style.configure("Map.TFrame", background="#e5ebf3")
        style.configure("TLabel", foreground="#202630", background="#ffffff")
        style.configure("Header.TLabel", foreground="#141b27", background="#f2f3f8",
                        font=("Microsoft YaHei UI", 22, "bold"))
        style.configure("Subtitle.TLabel", foreground="#596477", background="#f2f3f8")
        style.configure("Section.TLabel", font=("Microsoft YaHei UI", 14, "bold"))
        style.configure("Quiet.TLabel", foreground="#566174")
        style.configure("Status.TLabel", foreground="#174679", background="#e9f3ff", padding=12)
        style.configure("TButton", padding=(9, 5), background="#eef2fa", foreground="#263958",
                        borderwidth=0, focusthickness=1)
        style.configure("Map.TButton", padding=(4, 2), background="#ffffff",
                        font=("Segoe UI", 13, "bold"))
        style.configure("Primary.TButton", background="#096bdb", foreground="#ffffff",
                        font=("Microsoft YaHei UI", 10, "bold"))
        style.map("Primary.TButton", background=[("disabled", "#dfe7f5"), ("active", "#095ab8")],
                  foreground=[("disabled", "#48645a"), ("!disabled", "#ffffff")])
        style.configure("TCombobox", padding=6, arrowsize=16)
        style.configure("TEntry", padding=6, fieldbackground="#f5f7fc")

        shell = ttk.Frame(root, padding=(18, 12, 18, 12), style="Shell.TFrame")
        shell.pack(fill="both", expand=True)
        header = ttk.Frame(shell, style="Shell.TFrame")
        header.pack(fill="x", pady=(0, 10))
        ttk.Label(header, text="TetherPin", style="Header.TLabel").pack(side="left")
        ttk.Label(header, text=app_updates.VERSION, style="Subtitle.TLabel").pack(side="left", padx=10)

        footer = ttk.Frame(shell, style="Shell.TFrame")
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Label(footer, text="Copyright © 2026 xmz28", style="Subtitle.TLabel").pack(side="right")

        preferences = load_preferences()
        tabs = self.tabs = ttk.Notebook(shell)
        tabs.pack(fill="both", expand=True)
        content = ttk.Frame(tabs, padding=(0, 10, 0, 0), style="Shell.TFrame")
        self.location_page = content
        tabs.add(content, text="  定位  ")
        self.transfer_page = TransferPage(tabs, preferences.get("receive_folder"))
        tabs.add(self.transfer_page, text="  局域网收件箱  ")
        self.airplay_page = AirPlayPage(tabs)
        tabs.add(self.airplay_page, text="  投屏  ")
        self.about = AboutPage(tabs, self.update_busy, self.close)
        tabs.add(self.about, text="  关于  ")
        index = preferences.get("tab")
        if type(index) is int and 0 <= index < len(tabs.tabs()):
            tabs.select(index)
        tabs.bind("<<NotebookTabChanged>>", self.tab_changed)
        content.columnconfigure(0, weight=1)
        content.rowconfigure(0, weight=1)
        self.map = MapPicker(content, self.pick_location, self.queue_location_save)
        self.map.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        controls = ttk.Frame(content, style="Panel.TFrame")
        controls.grid(row=0, column=1, sticky="nsew")
        controls.rowconfigure(0, weight=1)
        controls.columnconfigure(0, weight=1)
        self.sidebar = ScrollPanel(controls)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        side = self.sidebar.body
        side.columnconfigure(0, weight=1)
        ttk.Label(side, text="连接 iPhone", style="Section.TLabel").grid(row=0, sticky="w")
        ttk.Label(side, textvariable=self.usb_status, style="Quiet.TLabel", wraplength=220).grid(
            row=1, sticky="ew", pady=(5, 7)
        )
        usb_actions = ttk.Frame(side, style="Panel.TFrame")
        usb_actions.grid(row=2, sticky="w", pady=(0, 12))
        self.install_button = ttk.Button(
            usb_actions, text="安装 USB 支持", command=self.install_apple_devices
        )
        self.install_button.grid(row=0, column=0, padx=(0, 6))
        self.install_button.grid_remove()
        ttk.Button(usb_actions, text="打开 Apple 设备", command=self.launch_apple_devices).grid(
            row=0, column=1
        )
        ttk.Separator(side).grid(row=3, sticky="ew", pady=(0, 9))
        ttk.Label(side, text="选择位置", style="Section.TLabel").grid(row=4, sticky="w")
        ttk.Label(side, text="地点预设", style="Quiet.TLabel").grid(row=5, sticky="w", pady=(6, 4))
        self.selector = ttk.Combobox(
            side, textvariable=self.place, values=(*PRESETS, CUSTOM), state="readonly", width=25,
        )
        self.selector.grid(row=6, sticky="ew", pady=(0, 9))
        self.selector.bind("<<ComboboxSelected>>", self.select_place)

        fields = ttk.Frame(side, style="Panel.TFrame")
        fields.grid(row=7, sticky="ew")
        for column, label, value in ((0, "纬度", self.latitude), (1, "经度", self.longitude)):
            fields.columnconfigure(column, weight=1)
            ttk.Label(fields, text=label, style="Quiet.TLabel").grid(row=0, column=column, sticky="w")
            entry = ttk.Entry(fields, textvariable=value, width=11)
            entry.grid(row=1, column=column, sticky="ew",
                       padx=(0, 6) if column == 0 else (6, 0), pady=(5, 0))
            entry.bind("<Return>", self.sync_pin)
            entry.bind("<FocusOut>", self.sync_pin)
            if column == 0:
                self.lat_entry = entry
            else:
                self.lon_entry = entry

        self.location_button = ttk.Button(side, text="使用电脑当前位置", command=self.locate_computer)
        self.location_button.grid(row=8, sticky="ew", pady=(8, 9))
        footer = ttk.Frame(controls, style="Panel.TFrame", padding=(14, 0, 14, 12))
        footer.grid(row=1, column=0, sticky="ew")
        ttk.Separator(footer).pack(fill="x", pady=(0, 8))
        actions = ttk.Frame(footer, style="Panel.TFrame")
        actions.pack(fill="x", pady=(0, 8))
        self.start_button = ttk.Button(
            actions, text="开始模拟", style="Primary.TButton", command=self.start
        )
        self.start_button.pack(side="left", fill="x", expand=True)
        self.stop_button = ttk.Button(actions, text="停止", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=(7, 0))
        ttk.Label(footer, textvariable=self.status, style="Status.TLabel", wraplength=234,
                  justify="left").pack(fill="x")
        ttk.Label(side, text="常用地点", style="Quiet.TLabel").grid(
            row=9, sticky="w", pady=(3, 4)
        )
        self.favorite_buttons = []
        for index in range(3):
            favorite = ttk.Frame(side, style="Panel.TFrame")
            favorite.grid(row=10 + index, sticky="ew", pady=(0, 4))
            button = ttk.Button(favorite, command=lambda slot=index: self.use_favorite(slot))
            button.pack(side="left", fill="x", expand=True)
            options = ttk.Menubutton(favorite, text="···", width=3)
            options.pack(side="left", padx=(5, 0))
            menu = tk.Menu(options, tearoff=False)
            menu.add_command(label="保存当前选点…", command=lambda slot=index: self.save_favorite(slot))
            menu.add_command(label="重命名…", command=lambda slot=index: self.rename_favorite(slot))
            menu.add_command(label="清空收藏位", command=lambda slot=index: self.clear_favorite(slot))
            options.configure(menu=menu)
            self.favorite_buttons.append((button, menu))

        self.advanced_button = ttk.Button(side, text="定位参数 ▸", command=self.toggle_parameters)
        self.advanced_button.grid(row=13, sticky="ew", pady=(3, 4))
        self.advanced = ttk.Frame(side, style="Panel.TFrame")
        self.advanced.grid(row=14, sticky="ew", pady=(0, 7))
        for column, label, value in ((0, "海拔（米）", self.altitude), (1, "HDOP", self.hdop)):
            self.advanced.columnconfigure(column, weight=1)
            ttk.Label(self.advanced, text=label, style="Quiet.TLabel").grid(row=0, column=column)
            entry = ttk.Entry(self.advanced, textvariable=value, width=11)
            entry.grid(row=1, column=column, sticky="ew", padx=3, pady=(4, 0))
            entry.bind("<FocusOut>", self.queue_location_save)
            entry.bind("<Return>", self.queue_location_save)
        self.advanced.grid_remove()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.restore_location(preferences.get("location"))
        self.refresh_favorites()
        root.after(75, self.poll)
        root.after(300, self.check_usb_support)
        root.after(2500, self.poll_usb_device)

    def toggle_parameters(self):
        visible = bool(self.advanced.grid_info())
        if visible:
            self.advanced.grid_remove()
        else:
            self.advanced.grid()
        self.advanced_button.configure(text="定位参数 ▸" if visible else "定位参数 ▾")

    @staticmethod
    def saved_point(raw):
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            return None
        try:
            lat, lon = map(float, raw)
            coordinate(lat, True)
            coordinate(lon, False)
            return lat, lon
        except (ValueError, TypeError):
            return None

    def set_parameters(self, raw):
        try:
            altitude, hdop = location_parameters(*map(float, raw))
        except (ValueError, TypeError):
            altitude, hdop = 10.0, 0.9
        self.altitude.set(str(altitude))
        self.hdop.set(str(hdop))

    def restore_location(self, saved):
        saved = saved if isinstance(saved, dict) else {}
        point = self.saved_point(saved.get("point"))
        place = saved.get("place")
        if point and isinstance(place, str) and place in PRESETS and point == PRESETS[place]:
            self.place.set(place)
            self.select_place()
        elif point:
            self.pick_location(*point)
        else:
            self.select_place()
        view = saved.get("view")
        if isinstance(view, list) and len(view) == 3:
            center = self.saved_point(view[:2])
            zoom = view[2]
            if center and type(zoom) in (int, float) and 2 <= zoom <= 19:
                self.map.set_view(*center, zoom)
        self.set_parameters(saved.get("parameters"))
        favorites = saved.get("favorites")
        if isinstance(favorites, list):
            for index, favorite in enumerate(favorites[:3]):
                if (isinstance(favorite, dict) and isinstance(favorite.get("name"), str)
                        and self.saved_point(favorite.get("point"))):
                    self.favorites[index] = favorite

    def queue_location_save(self, _event=None):
        if self.location_save_job is not None:
            self.root.after_cancel(self.location_save_job)
        self.location_save_job = self.root.after(350, self.save_location)

    def save_location(self):
        if self.location_save_job is not None:
            self.root.after_cancel(self.location_save_job)
            self.location_save_job = None
        point = self.saved_point((self.latitude.get(), self.longitude.get())) or self.map.pin
        try:
            parameters = location_parameters(float(self.altitude.get()), float(self.hdop.get()))
        except ValueError:
            saved = load_preferences().get("location")
            parameters = saved.get("parameters") if isinstance(saved, dict) else None
        save_preferences(location={
            "place": self.place.get(), "point": point,
            "view": [self.map.center_lat, self.map.center_lon, self.map.zoom],
            "parameters": parameters, "favorites": self.favorites,
        })

    def refresh_favorites(self):
        for index, (button, menu) in enumerate(self.favorite_buttons):
            favorite = self.favorites[index]
            button.configure(text=favorite["name"] if favorite else f"＋ 收藏 {index + 1}")
            for item in (1, 2):
                menu.entryconfigure(item, state="normal" if favorite else "disabled")

    def use_favorite(self, index):
        if self.worker:
            return
        favorite = self.favorites[index]
        if not favorite:
            self.save_favorite(index)
            return
        point = self.saved_point(favorite["point"])
        self.pick_location(*point)
        self.map.set_pin(*point, recenter=True)
        self.set_parameters(favorite.get("parameters"))
        self.queue_location_save()

    def save_favorite(self, index):
        if self.worker:
            return
        try:
            point = self.coordinates()
            parameters = location_parameters(float(self.altitude.get()), float(self.hdop.get()))
        except ValueError:
            self.status.set("请先选取有效坐标，并检查海拔和 HDOP。")
            return
        favorite = self.favorites[index]
        name = self.ask_favorite_name(favorite["name"] if favorite else f"收藏 {index + 1}")
        if name:
            self.favorites[index] = {"name": name, "point": point, "parameters": parameters}
            self.refresh_favorites()
            self.save_location()

    def ask_favorite_name(self, initial):
        name = simpledialog.askstring("常用地点", "地点名称", initialvalue=initial, parent=self.root)
        return name.strip()[:20] if name else None

    def rename_favorite(self, index):
        favorite = self.favorites[index]
        name = self.ask_favorite_name(favorite["name"])
        if name:
            favorite["name"] = name
            self.refresh_favorites()
            self.save_location()

    def clear_favorite(self, index):
        self.favorites[index] = None
        self.refresh_favorites()
        self.save_location()

    def tab_changed(self, event):
        selected = event.widget.select()
        if selected == str(self.transfer_page):
            self.transfer_page.start()
            self.transfer_page.refresh_smb()
        elif selected == str(self.airplay_page):
            self.airplay_page.refresh()

    def check_usb_support(self):
        def check():
            from usb_support import has_apple_usb_driver

            self.messages.put(("usb_support", has_apple_usb_driver()))

        threading.Thread(target=check, daemon=True).start()

    def poll_usb_device(self):
        if self.tabs.select() == str(self.location_page):
            self.check_usb_device()
        self.root.after(2500, self.poll_usb_device)

    def check_usb_device(self):
        if self.usb_driver is False or self.worker is not None or self.device_probe_running:
            return
        self.device_probe_running = True

        async def connected():
            from pymobiledevice3.usbmux import list_devices

            return any(device.is_usb for device in await asyncio.wait_for(list_devices(), 2))

        def check():
            try:
                present = asyncio.run(connected())
            except Exception:
                present = None
            self.messages.put(("usb_device", present))

        threading.Thread(target=check, daemon=True).start()

    def pick_location(self, latitude, longitude):
        self.place.set(CUSTOM)
        self.latitude.set(f"{latitude:.6f}")
        self.longitude.set(f"{longitude:.6f}")
        self.map.set_pin(latitude, longitude)
        self.select_place()
        self.queue_location_save()

    def coordinates(self):
        latitude, longitude = float(self.latitude.get()), float(self.longitude.get())
        coordinate(latitude, True)
        coordinate(longitude, False)
        return latitude, longitude

    def sync_pin(self, _event=None):
        if self.worker or self.place.get() != CUSTOM:
            return
        try:
            point = self.coordinates()
        except ValueError:
            return
        if self.map.pin and all(abs(a - b) < 0.000001 for a, b in zip(self.map.pin, point)):
            return
        self.map.set_pin(*point, recenter=True)

    def select_place(self, _event=None, *, recenter=True):
        preset = PRESETS.get(self.place.get())
        if preset:
            self.latitude.set(str(preset[0]))
            self.longitude.set(str(preset[1]))
            if recenter:
                self.map.set_pin(*preset, recenter=True)
        state = "readonly" if preset or self.worker else "normal"
        self.lat_entry.configure(state=state)
        self.lon_entry.configure(state=state)

    def launch_apple_devices(self):
        try:
            open_apple_devices()
        except OSError:
            self.status.set("请从 Microsoft Store 安装 Apple 设备，并完成 iPhone 信任配对。")

    def install_apple_devices(self):
        winget = shutil.which("winget.exe")
        if not winget:
            self.open_apple_store()
            return
        if not messagebox.askyesno(
            "安装 Apple 设备",
            "通过 Microsoft Store 下载并安装 Apple 设备及其 USB 支持。"
            "继续即同意商店来源和软件包的安装条款。",
            parent=self.root,
        ):
            return
        self.install_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.status.set("正在通过 Microsoft Store 安装 Apple 设备…")
        threading.Thread(target=self.run_apple_install, args=(winget,), daemon=True).start()

    def open_apple_store(self):
        try:
            os.startfile(APPLE_STORE_URI)
        except OSError:
            from webbrowser import open as open_url

            open_url(f"https://apps.microsoft.com/detail/{APPLE_DEVICES_ID}")
        self.status.set("请在 Microsoft Store 安装 Apple 设备，再连接并解锁 iPhone。")

    def run_apple_install(self, winget):
        command = [
            winget, "install", "--id", APPLE_DEVICES_ID, "--source", "msstore", "--exact",
            "--no-upgrade", "--accept-source-agreements", "--accept-package-agreements",
            "--disable-interactivity",
        ]
        try:
            result = subprocess.run(command, creationflags=subprocess.CREATE_NO_WINDOW, check=False)
        except OSError:
            self.messages.put(("install_done", False))
        else:
            self.messages.put(("install_done", result.returncode == 0))

    def locate_computer(self):
        if self.worker or self.locating:
            return
        self.locating = True
        self.location_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.status.set("正在获取 Windows 位置（可使用 Wi-Fi 等定位来源）…")
        threading.Thread(target=self.query_computer_location, daemon=True).start()

    def query_computer_location(self):
        from computer_location import locate_computer

        try:
            position = locate_computer(self.update)
        except Exception:
            self.messages.put(("location_done", None))
        else:
            self.messages.put(("location_done", position))

    def start(self):
        if self.worker is not None or self.locating:
            return
        try:
            latitude, longitude = self.coordinates()
        except ValueError:
            self.status.set("请输入十进制度坐标。纬度 −90 至 90，经度 −180 至 180。")
            return
        try:
            altitude, hdop = location_parameters(float(self.altitude.get()), float(self.hdop.get()))
        except ValueError:
            self.status.set("海拔范围 −12000 至 100000 米，HDOP 范围 0.1 至 99.9。")
            return
        self.sync_pin()
        self.save_location()
        self.map.pick_enabled = False
        self.stopped.clear()
        self.status.set("正在准备 USB 定位…")
        self.worker = threading.Thread(target=self.run, args=(latitude, longitude, altitude, hdop), daemon=True)
        self.selector.configure(state="disabled")
        self.lat_entry.configure(state="readonly")
        self.lon_entry.configure(state="readonly")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.install_button.configure(state="disabled")
        self.location_button.configure(state="disabled")
        self.worker.start()

    def stop(self):
        self.stopped.set()
        self.stop_button.configure(state="disabled")
        self.status.set("正在停止…")

    def close(self):
        self.save_location()
        save_preferences(tab=self.tabs.index(self.tabs.select()),
                         receive_folder=str(self.transfer_page.folder))
        self.transfer_page.stop()
        self.airplay_page.stop()
        if self.worker is None:
            self.root.destroy()
        else:
            self.closing = True
            self.stop()

    def update_busy(self):
        if (self.worker is not None or self.airplay_page.process is not None
                or self.airplay_page.preparing or self.transfer_page.smb_busy):
            return True
        session = self.transfer_page.session
        if session is None:
            return False
        with session.lock:
            return bool(session.clients)

    def poll(self):
        while True:
            try:
                kind, message = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "usb_support":
                self.usb_driver = message
                if message is False:
                    self.install_button.grid()
                    self.usb_status.set("未检测到 Apple USB 驱动。")
                else:
                    self.install_button.grid_remove()
                    self.usb_status.set("请插入 iPhone，解锁并信任电脑。")
                    self.check_usb_device()
            elif kind == "usb_device":
                self.device_probe_running = False
                if self.worker is None and self.usb_driver is not False:
                    if message is True:
                        self.usb_status.set("检测到 USB 设备 · 可选点并开始模拟。")
                    elif message is False:
                        self.usb_status.set("未检测到 USB 设备 · 请插线、解锁并信任电脑。")
                    else:
                        self.usb_status.set("暂无法读取设备 · 可在 Apple 设备中确认连接。")
            elif kind == "location_done":
                self.locating = False
                self.location_button.configure(state="normal")
                self.start_button.configure(state="normal")
                if message:
                    latitude, longitude, source = message
                    self.pick_location(latitude, longitude)
                    self.map.set_pin(latitude, longitude, recenter=True)
                    self.status.set(f"已选取{source}。可在地图上微调后开始模拟。")
                else:
                    self.status.set("本机定位失败。请检查 Windows 定位权限和网络，或在地图上选点。")
            elif kind == "install_done":
                self.install_button.configure(state="normal")
                self.start_button.configure(state="normal")
                if message:
                    self.check_usb_support()
                    self.launch_apple_devices()
                    self.usb_status.set("Apple 设备已就绪。请连接 iPhone 并完成信任配对。")
                else:
                    self.open_apple_store()
            elif kind == "done":
                if self.closing:
                    self.root.destroy()
                    return
                self.worker = None
                self.selector.configure(state="readonly")
                self.start_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
                self.install_button.configure(state="normal")
                self.location_button.configure(state="normal")
                self.map.pick_enabled = True
                self.select_place(recenter=False)
                self.status.set(message)
                self.check_usb_device()
            elif not self.stopped.is_set():
                self.status.set(message)
        self.root.after(75, self.poll)

    def update(self, message):
        self.messages.put(("status", message))

    def run(self, latitude, longitude, altitude, hdop):
        try:
            from import_diplay_identity import IdentityImportError
            from local_mfi_v3_helper import ProviderError

            from iap2_location_bridge_windows import cli
        except ImportError as error:
            self.messages.put(("done", f"无法加载定位组件（{error.name}）。"))
            return

        sent = False
        connected = False
        result = "已停止。"

        def report(**event):
            nonlocal sent, connected
            kind = event["event"]
            if kind == "device_connected":
                connected = True
                self.update("iPhone 已连接，正在认证定位配件…")
            elif kind == "authentication_succeeded" and not sent:
                self.update("认证已通过。请打开苹果地图并点击「我的位置」。")
            elif kind == "location_requested":
                if not sent:
                    self.update("iPhone 已请求定位，正在发送坐标…")
            elif kind == "location_link_acknowledged":
                sent = True
                self.update("坐标已发送。请用苹果地图确认蓝点。必要时关闭定位服务约 10 秒再打开。")

        async def send(provider):
            args = SimpleNamespace(
                transport="usb", command="send", auth_helper=None, duration=900, interval=1,
                latitude=latitude, longitude=longitude, altitude=altitude, hdop=hdop,
            )
            task = asyncio.create_task(cli.run(args, provider=provider, report=report))
            try:
                while not task.done() and not self.stopped.is_set():
                    await asyncio.sleep(0.1)
                if not task.done():
                    task.cancel()
                await task
            except asyncio.CancelledError:
                if not self.stopped.is_set():
                    raise

        try:
            provider = prepare_identity(self.stopped, self.update)
            if provider is not None and not self.stopped.is_set():
                self.update("正在连接 iPhone…")
                asyncio.run(send(provider))
                if sent:
                    result = RESTORE
                elif not self.stopped.is_set():
                    result = "本次未发送坐标。请检查定位服务和「系统自定义」，再打开苹果地图重试。"
        except (IdentityImportError, ProviderError, urllib.error.URLError) as error:
            result = f"认证材料准备失败（{type(error).__name__}）。请检查 GitHub 网络连接后重试。"
        except Exception as error:
            if sent:
                result = RESTORE
            elif self.stopped.is_set():
                result = "已停止。"
            elif connected:
                result = f"连接中断（{type(error).__name__}）。请保持 iPhone 解锁、插线后重试。"
            else:
                result = "未连接到 iPhone。请打开 Apple 设备、解锁并信任。缺少驱动时可点「安装 Apple USB 支持」。"
        if self.stopped.is_set() and not sent:
            result = "已停止。"
        self.messages.put(("done", result))


def main():
    if getattr(sys, "frozen", False) and len(sys.argv) == 5 and sys.argv[1] == "--apply-update":
        target = Path(sys.argv[2])
        folder = Path(sys.executable).parent
        try:
            app_updates.apply_update(target, folder / app_updates.EXE, *sys.argv[3:])
            subprocess.Popen(
                [str(target), "--cleanup-update", str(folder)], cwd=target.parent,
                env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
            )
        except (OSError, ValueError) as error:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("更新失败", f"{error}\n\n下载文件：{folder}", parent=root)
            root.destroy()
        return
    if getattr(sys, "frozen", False) and len(sys.argv) == 3 and sys.argv[1] == "--cleanup-update":
        threading.Thread(target=app_updates.cleanup_installer, args=(Path(sys.argv[2]),),
                         daemon=True).start()
    root = TkinterDnD.Tk()
    app = LocationApp(root)
    if "--lan-host" in sys.argv[1:]:
        app.tabs.select(app.transfer_page)
        root.after(700, app.transfer_page.start_on_login)
        root.after(50, root.iconify)
    root.mainloop()


if __name__ == "__main__":
    main()
