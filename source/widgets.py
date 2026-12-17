"""Small, DPI-aware controls for the ReceiptDesk Windows client."""

import ctypes
from ctypes import wintypes as wt
import tkinter as tk
from tkinter import font as tkfont
from functools import lru_cache

INK = "#172b37"
TEXT = "#384f5b"
SUB = "#627684"
TEAL = "#007965"
MINT = "#e4f6f0"
LINE = "#dce5e9"
BASE = "#f3f6f8"
WHITE = "#ffffff"
FACE = "Microsoft YaHei UI"
GLYPHS = {
    "add": "\ue710",
    "folder": "\ue8b7",
    "help": "\ue897",
    "up": "\ue74a",
    "down": "\ue74b",
    "trash": "\ue74d",
    "edit": "\ue70f",
    "open": "\ue8a7",
    "left": "\ue76b",
    "right": "\ue76c",
    "next": "\ue70d",
    "shield": "\ue72e",
    "merge": "\ue8c8",
    "document": "\ue8a5",
    "list": "\ue8fd",
    "info": "\ue946",
    "zoom": "\ue8a3",
    "check": "\ue73e",
    "layout": "\ue8a9",
    "close": "\ue711",
}


@lru_cache(maxsize=64)
def face(size=14, bold=False, family=FACE):
    return tkfont.Font(family=family, size=-size, weight="bold" if bold else "normal")


def truncate(text, font, width):
    if font.measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if font.measure(text[:middle] + "…") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low] + "…"


def rounded(canvas, x, y, w, h, r, color, outline=""):
    r = min(w / 2, h / 2, r)
    return canvas.create_polygon(
        x + r,
        y,
        x + w - r,
        y,
        x + w,
        y,
        x + w,
        y + r,
        x + w,
        y + h - r,
        x + w,
        y + h,
        x + w - r,
        y + h,
        x + r,
        y + h,
        x,
        y + h,
        x,
        y + h - r,
        x,
        y + r,
        x,
        y,
        smooth=True,
        splinesteps=24,
        fill=color,
        outline=outline,
    )


def tick(canvas, x, y, size, checked, mixed=False, disabled=False):
    color = "#b5c4c8" if disabled else TEAL
    rounded(
        canvas,
        x,
        y,
        size,
        size,
        size * 0.24,
        color if checked or mixed else WHITE,
        color if checked or mixed else "#a6b8be",
    )
    width = max(2, round(size * 0.11))
    if mixed:
        canvas.create_line(
            x + size * 0.24,
            y + size * 0.5,
            x + size * 0.76,
            y + size * 0.5,
            fill=WHITE,
            width=width,
        )
    elif checked:
        canvas.create_line(
            x + size * 0.22,
            y + size * 0.52,
            x + size * 0.42,
            y + size * 0.72,
            x + size * 0.79,
            y + size * 0.30,
            fill=WHITE,
            width=width,
            capstyle="round",
            joinstyle="round",
        )


class Button(tk.Canvas):
    def __init__(
        self, parent, px, text, command, icon="", kind="plain", height=36, width=None, size=14
    ):
        self.px = px
        self.title = text
        self.icon = icon
        self.kind = kind
        self.command = command
        self.disabled = False
        self.hover = False
        self.pressed = False
        self.font = face(px(size), kind in ("primary", "outline"))
        self.symbol = face(px(size + 2), False, "Segoe MDL2 Assets")
        gap = px(8) if icon and text else 0
        self.content = self.font.measure(text) + (px(size + 2) if icon else 0) + gap
        width_px = px(width) if width else self.content + px(30 if kind != "plain" else 18)
        super().__init__(
            parent,
            width=width_px,
            height=px(height),
            bg=parent.cget("bg"),
            takefocus=True,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.bind("<Configure>", self.paint)
        self.bind("<Enter>", lambda e: self.highlight(True))
        self.bind("<Leave>", lambda e: self.highlight(False))
        self.bind("<ButtonPress-1>", self.press)
        self.bind("<ButtonRelease-1>", self.release)
        self.bind("<Return>", lambda e: self.invoke())
        self.bind("<space>", lambda e: self.invoke())
        self.bind("<FocusIn>", self.paint)
        self.bind("<FocusOut>", self.paint)

    def enable(self, value):
        self.disabled = not value
        self.configure(cursor="hand2" if value else "arrow", takefocus=value)
        self.paint()

    def highlight(self, value):
        self.hover = value
        self.paint()

    def press(self, event):
        if not self.disabled:
            self.pressed = True
            self.paint()

    def release(self, event):
        pressed = self.pressed
        self.pressed = False
        self.paint()
        if pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        if not self.disabled:
            self.command()

    def paint(self, event=None):
        self.delete("all")
        p = self.px
        w, h = self.winfo_width(), self.winfo_height()
        if w < 3:
            return
        bg, fg, border = self.cget("bg"), TEXT, ""
        if self.kind == "primary":
            bg, fg = TEAL, WHITE
        if self.kind == "outline":
            fg, border = TEAL, "#92c7ba"
        if self.kind == "border":
            border = "#cddade"
        if self.disabled:
            fg, bg, border = "#9eacb5", ("#edf2f4" if self.kind == "primary" else bg), ""
        elif self.hover or self.pressed:
            if self.kind == "primary":
                bg = "#00594d" if self.pressed else "#006957"
            else:
                bg, fg = "#e7f6f1", TEAL
                if self.icon == "trash":
                    bg, fg = "#fff0ef", "#b44238"
        if self.focus_get() == self:
            border = "#589cbd"
        rounded(self, 1, 1, w - 2, h - 2, p(8), bg, border)
        x = (w - self.content) / 2
        if self.icon == "folder":
            left = round(x)
            top = round(h / 2 - p(7))
            self.create_line(
                *[
                    (left + p(u), top + p(v))
                    for u, v in [
                        (0, 13),
                        (0, 1),
                        (1, 0),
                        (6, 0),
                        (8, 2),
                        (15, 2),
                        (16, 3),
                        (16, 13),
                        (15, 14),
                        (1, 14),
                        (0, 13),
                        (0, 5),
                        (16, 5),
                    ]
                ],
                fill=fg,
                width=max(1, p(1.2)),
                joinstyle="round",
                capstyle="round",
            )
        elif self.icon:
            self.create_text(x + p(8), h / 2, text=GLYPHS[self.icon], font=self.symbol, fill=fg)
        if self.title:
            self.create_text(w - x, h / 2, text=self.title, font=self.font, fill=fg, anchor="e")


class Panel(tk.Canvas):
    def __init__(self, parent, px):
        super().__init__(parent, highlightthickness=0, bd=0, width=1, height=1, bg=BASE)
        self.body = tk.Frame(self, bg=WHITE)
        self.px = px
        self.bind("<Configure>", self.resize)

    def resize(self, event):
        self.delete("all")
        p = self.px
        rounded(self, 1, 1, event.width - 2, event.height - 2, p(14), WHITE, LINE)
        inset = p(6)
        self.body.place(
            x=inset, y=inset, width=event.width - 2 * inset, height=event.height - 2 * inset
        )


def accept_files(root, callback):
    """Receive file drops on this window only. Keep the native callback alive."""
    native = ctypes.windll.comctl32
    shell = ctypes.windll.shell32
    handle = wt.HWND(int(root.wm_frame(), 16))
    pointer = ctypes.c_size_t
    result = ctypes.c_ssize_t
    proc = ctypes.WINFUNCTYPE(result, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, pointer, pointer)
    native.SetWindowSubclass.argtypes = (wt.HWND, proc, pointer, pointer)
    native.RemoveWindowSubclass.argtypes = (wt.HWND, proc, pointer)
    native.DefSubclassProc.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    native.DefSubclassProc.restype = result
    shell.DragQueryFileW.argtypes = (wt.HANDLE, wt.UINT, wt.LPWSTR, wt.UINT)
    shell.DragFinish.argtypes = (wt.HANDLE,)
    shell.DragAcceptFiles.argtypes = (wt.HWND, wt.BOOL)

    @proc
    def receive(hwnd, msg, wp, lp, subclass, data):
        if msg == 0x0233:  # WM_DROPFILES
            paths = []
            try:
                for i in range(shell.DragQueryFileW(wp, 0xFFFFFFFF, None, 0)):
                    length = shell.DragQueryFileW(wp, i, None, 0)
                    buf = ctypes.create_unicode_buffer(length + 1)
                    shell.DragQueryFileW(wp, i, buf, len(buf))
                    paths.append(buf.value)
            finally:
                shell.DragFinish(wp)
            if paths:
                root.after_idle(callback, paths)
            return 0
        if msg == 0x0082:  # WM_NCDESTROY
            native.RemoveWindowSubclass(hwnd, receive, subclass)
        return native.DefSubclassProc(hwnd, msg, wp, lp)

    if not native.SetWindowSubclass(handle, receive, 1, 0):
        return False
    root.drop_callback = receive
    shell.DragAcceptFiles(handle, True)
    return True
