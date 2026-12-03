"""Scrollable sidebar that keeps controls accessible on high-DPI displays."""
import tkinter as tk
from contextlib import suppress
from tkinter import ttk


class ScrollPanel(ttk.Frame):
    def __init__(self, parent, *, fill_viewport=False, padding=(14, 12)):
        super().__init__(parent, style="Panel.TFrame")
        self.fill_viewport = fill_viewport
        self.canvas = tk.Canvas(
            self, background="white", highlightthickness=0, width=1 if fill_viewport else 300
        )
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas, style="Panel.TFrame", padding=padding)
        self.window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind("<Configure>", self.update_layout)
        self.canvas.bind("<Configure>", self.update_layout)
        self.top = self.winfo_toplevel()
        self.wheel_binding = self.top.bind("<MouseWheel>", self.wheel, add="+")
        self.bind("<Destroy>", self.remove_wheel_binding)

    def remove_wheel_binding(self, event):
        if event.widget is self:
            with suppress(tk.TclError):
                self.top.unbind("<MouseWheel>", self.wheel_binding)

    def update_layout(self, _event=None):
        content_height = self.body.winfo_reqheight()
        visible_height = self.canvas.winfo_height()
        if self.fill_viewport:
            self.canvas.itemconfigure(self.window, height=max(content_height, visible_height))
        else:
            self.canvas.configure(width=self.body.winfo_reqwidth())
        self.canvas.itemconfigure(self.window, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if content_height > visible_height:
            self.bar.pack(side="right", fill="y")
        else:
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def wheel(self, event):
        target = self.winfo_containing(event.x_root, event.y_root)
        while target is not None:
            if target is self:
                if self.body.winfo_reqheight() > self.canvas.winfo_height():
                    self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
                return "break"
            target = target.master
