from pathlib import Path
import tkinter as tk
from tkinter import ttk
import queue
from receipts import LAYOUTS, allocate, pdf
from proofs import IMAGE_EXTENSIONS
from widgets import (
    Button,
    Panel,
    accept_files,
    face,
    truncate,
    tick,
    rounded,
    INK,
    BASE,
    WHITE,
    MINT,
    TEAL,
    TEXT,
    SUB,
    LINE,
    GLYPHS,
    FACE,
)


class Workspace:
    def __init__(self, root, initial):
        self.root = root
        self.scale = max(1, round(root.winfo_fpixels("1i") / 96, 2))
        p = self.px
        root.title("报销助手  ·  ReceiptDesk")
        root.configure(bg=BASE)
        width = min(p(1180), root.winfo_screenwidth() - p(32))
        height = min(p(754), root.winfo_screenheight() - p(84))
        root.geometry(f"{width}x{height}")
        root.minsize(min(p(908), width), min(p(540), height))
        root.iconbitmap(str(Path(__file__).with_name("desk.ico")))
        root.option_add("*Font", (FACE, 10))
        self.items = []
        self.pictures = {}
        self.ocr_cache = {}
        self.links = {}
        self.busy = False
        self.start_dir = None
        self.events = queue.Queue()
        self.preview_task = None
        self.photo = None
        self.buttons = []
        self.selected = None
        self.page = 0
        self.targets = {}
        self.first = tk.BooleanVar(value=False)
        self.mode = tk.StringVar(value=LAYOUTS["original"])
        self.status = tk.StringVar(value="")
        self.summary = tk.StringVar()
        self.logo = self.asset("logo.png", 36)
        self.art = self.asset("welcome.png", 268)
        self.create_header()
        self.content = tk.Frame(root, bg=BASE)
        self.content.pack(expand=True, fill="both")
        self.create_welcome()
        self.create_workspace()
        self.draw()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda e: self.files() if not self.busy else None)
        root.bind("<Control-Shift-O>", lambda e: self.folder() if not self.busy else None)
        root.bind("<F2>", lambda e: self.edit())
        root.bind("<Escape>", lambda e: self.table.focus_set() if self.items else None)
        root.update_idletasks()
        try:
            self.accepts_drop = accept_files(root, self.drop)
        except (OSError, ValueError, AttributeError):
            self.accepts_drop = False
        if not self.accepts_drop:
            self.invite.configure(text="选择单据和凭证截图")
            self.subtitle.configure(text="支持 PDF、订单及支付截图，可按发票导出 Word")
        if initial:
            root.after(80, lambda: self.load(initial))

    def px(self, n):
        return round(self.scale * n)

    def asset(self, name, width):
        with pdf.open(Path(__file__).with_name(name)) as im:
            page = im[0]
            ratio = self.px(width) / page.rect.width
            pix = page.get_pixmap(matrix=pdf.Matrix(ratio, ratio), alpha=True)
            return tk.PhotoImage(data=pix.tobytes("png"), format="png")

    def label(self, parent, text, size=14, color=TEXT, bold=False, **kw):
        return tk.Label(
            parent,
            text=text,
            font=face(self.px(size), bold),
            fg=color,
            bg=parent.cget("bg"),
            bd=0,
            padx=0,
            pady=0,
            **kw,
        )

    def button(self, parent, title, action, icon="", kind="plain", **kw):
        button = Button(parent, self.px, title, action, icon, kind, **kw)
        self.buttons.append(button)
        return button

    def import_buttons(self, parent, large=False):
        p = self.px
        box = tk.Frame(parent, bg=parent.cget("bg"))
        h = 44 if large else 38
        size = 15 if large else 14
        self.button(
            box,
            "添加文件",
            self.files,
            "add",
            "primary",
            height=h,
            size=size,
            width=138 if large else 119,
        ).pack(side="left")
        self.button(
            box,
            "选择文件夹",
            self.folder,
            "folder",
            "border",
            height=h,
            size=size,
            width=146 if large else 130,
        ).pack(side="left", padx=(p(10), 0))
        return box

    def create_header(self):
        p = self.px
        bar = tk.Frame(self.root, bg=WHITE, height=p(72))
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Label(bar, image=self.logo, bg=WHITE, bd=0).pack(side="left", padx=(p(25), p(11)))
        self.label(bar, "报销助手", 21, INK, True).pack(side="left")
        self.label(bar, "ReceiptDesk", 15, SUB).pack(side="left", padx=p(10), pady=(p(4), 0))
        self.help_button = self.button(bar, "使用帮助", self.help, "help", size=13)
        self.help_button.pack(side="right", padx=(p(13), p(18)))
        self.header_actions = self.import_buttons(bar)
        self.proof_button = self.button(
            bar, "报销凭证", self.evidence, "document", "outline", height=38
        )
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")

    def create_welcome(self):
        p = self.px
        self.welcome = Panel(self.content, p)
        deck = self.welcome.body
        group = tk.Frame(deck, bg=WHITE)
        group.place(relx=0.5, rely=0.47, anchor="center")
        tk.Label(group, image=self.art, bg=WHITE, bd=0).pack()
        self.invite = self.label(group, "将 PDF、截图或文件夹拖到这里", 24, INK, True)
        self.invite.pack(pady=(p(14), p(10)))
        self.subtitle = self.label(
            group, "识别发票和行程单，批量改名、合并 PDF 或整理凭证为 Word", 14, SUB
        )
        self.subtitle.pack()
        self.import_buttons(group, True).pack(pady=(p(26), p(10)))
        self.idle_status = self.label(group, "", 13, TEAL, textvariable=self.status)
        self.idle_status.pack(pady=p(5))
        lock = tk.Frame(deck, bg=WHITE)
        lock.place(relx=0.5, rely=1, y=-p(28), anchor="s")
        tk.Label(
            lock,
            text=GLYPHS["shield"],
            font=face(p(16), False, "Segoe MDL2 Assets"),
            bg=WHITE,
            fg=TEAL,
            bd=0,
        ).pack(side="left", padx=(0, p(7)))
        self.label(lock, "文件仅在本机处理", 13, SUB).pack(side="left")

    def create_workspace(self):
        p = self.px
        self.workspace = tk.Frame(self.content, bg=BASE)
        foot = tk.Frame(self.workspace, bg=WHITE, height=p(80))
        foot.pack(side="bottom", fill="x")
        foot.pack_propagate(False)
        tk.Frame(foot, bg=LINE, height=1).pack(fill="x")
        self.label(foot, "合并版式", 14, TEXT, True).pack(side="left", padx=(p(26), p(12)))
        self.mode_button = self.button(
            foot, "", self.layout_menu, kind="border", width=175, height=38
        )
        self.mode_button.pack(side="left")
        self.menu = tk.Menu(
            self.mode_button,
            tearoff=0,
            font=face(p(14)),
            bg=WHITE,
            fg=TEXT,
            activebackground=MINT,
            activeforeground=TEAL,
        )
        for label in LAYOUTS.values():
            self.menu.add_radiobutton(
                label=label, variable=self.mode, value=label, command=self.paint_layout
            )
        self.mode_button.bind("<Configure>", self.paint_layout, add="+")
        for event in (
            "<Enter>",
            "<Leave>",
            "<FocusIn>",
            "<FocusOut>",
            "<ButtonPress-1>",
            "<ButtonRelease-1>",
        ):
            self.mode_button.bind(event, lambda e: self.root.after_idle(self.paint_layout), add="+")
        self.only = tk.Canvas(
            foot,
            bg=WHITE,
            width=p(128),
            height=p(38),
            bd=0,
            highlightthickness=0,
            takefocus=True,
            cursor="hand2",
        )
        self.only.pack(side="left", padx=p(15))
        self.only.bind("<Button-1>", self.toggle_first)
        self.only.bind("<space>", self.toggle_first)
        self.only.bind("<FocusIn>", lambda e: self.update_count())
        self.only.bind("<FocusOut>", lambda e: self.update_count())
        self.export_button = self.button(
            foot, "合并为 PDF", self.export, "merge", "primary", width=150, height=43, size=15
        )
        self.export_button.pack(side="right", padx=(p(10), p(24)))
        self.rename_button = self.button(
            foot, "确认重命名", self.apply, "edit", "outline", width=143, height=43, size=15
        )
        self.rename_button.pack(side="right")
        notes = tk.Frame(self.workspace, bg=BASE, height=p(43))
        notes.pack(side="bottom", fill="x")
        notes.pack_propagate(False)
        self.label(notes, "", 13, TEXT, True, textvariable=self.summary).pack(
            side="right", padx=p(26)
        )
        self.label(notes, "", 13, SUB, textvariable=self.status, anchor="w").pack(
            side="left", padx=p(26), fill="x", expand=True
        )
        main = tk.Frame(self.workspace, bg=BASE)
        main.pack(expand=True, fill="both", padx=p(20), pady=(p(19), 0))
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(0, weight=63, uniform="pane")
        main.grid_columnconfigure(1, weight=37, uniform="pane")
        left = Panel(main, p)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, p(8)))
        right = Panel(main, p)
        right.grid(row=0, column=1, sticky="nsew", padx=(p(8), 0))
        self.create_list(left.body)
        self.create_preview(right.body)

    def paint_layout(self, event=None):
        c = self.mode_button
        c.delete("layout")
        c.create_text(
            self.px(14),
            self.px(19),
            text=self.mode.get(),
            anchor="w",
            fill=TEXT,
            font=face(self.px(14)),
            tags="layout",
        )
        c.create_text(
            self.px(153),
            self.px(19),
            text=GLYPHS["next"],
            fill=SUB,
            font=face(self.px(12), False, "Segoe MDL2 Assets"),
            tags="layout",
        )

    def layout_menu(self):
        c = self.mode_button
        self.paint_layout()
        self.menu.tk_popup(c.winfo_rootx(), c.winfo_rooty() - self.menu.winfo_reqheight())

    def toggle_first(self, event):
        if not self.busy:
            self.first.set(not self.first.get())
            self.update_count()

    def create_list(self, parent):
        p = self.px
        head = tk.Frame(parent, bg=WHITE, height=p(58))
        head.pack(fill="x", padx=p(12))
        head.pack_propagate(False)
        self.label(head, "单据清单", 17, INK, True).pack(side="left", padx=(p(4), p(10)))
        self.number = self.label(head, "", 14, TEAL, True)
        self.number.pack(side="left")
        self.button(head, "清空", self.clear, "trash", size=13).pack(side="right")
        tk.Frame(head, bg=LINE, height=p(17), width=1).pack(side="right", padx=p(6))
        self.edit_button = self.button(head, "改名", self.edit, "edit", size=13)
        self.edit_button.pack(side="right")
        self.down = self.button(head, "下移", lambda: self.move(1), "down", size=13)
        self.down.pack(side="right")
        self.up = self.button(head, "上移", lambda: self.move(-1), "up", size=13)
        self.up.pack(side="right")
        self.heading = tk.Canvas(parent, bg="#f5f8fa", height=p(41), bd=0, highlightthickness=0)
        self.heading.pack(fill="x")
        self.heading.bind("<Button-1>", self.header_click)
        self.heading.bind(
            "<Motion>", lambda e: self.heading.configure(cursor="hand2" if e.x < p(48) else "arrow")
        )
        self.scroll = ttk.Scrollbar(parent, orient="vertical", command=self.scroll_to)
        self.table = tk.Canvas(
            parent, bg=WHITE, bd=0, highlightthickness=0, width=1, height=1, takefocus=True
        )
        self.table.pack(fill="both", expand=True, side="left")
        self.table.configure(yscrollcommand=self.scroll.set)
        self.table.bind("<Configure>", self.resize_table)
        self.table.bind("<Button-1>", self.click)
        self.table.bind("<Double-1>", self.double)
        self.table.bind("<MouseWheel>", self.wheel)
        self.table.bind(
            "<Motion>", lambda e: self.table.configure(cursor="hand2" if e.x < p(48) else "arrow")
        )
        self.table.bind("<Up>", lambda e: self.navigate(-1))
        self.table.bind("<Down>", lambda e: self.navigate(1))
        self.table.bind("<space>", lambda e: self.toggle(self.index()))
        self.table.bind("<Return>", lambda e: self.edit())
        self.table.bind("<Control-a>", lambda e: self.header_click())
        self.table.bind("<Alt-Up>", lambda e: self.move(-1) if not self.busy else None)
        self.table.bind("<Alt-Down>", lambda e: self.move(1) if not self.busy else None)
        self.row_height = p(52)

    def create_preview(self, parent):
        p = self.px
        head = tk.Frame(parent, bg=WHITE, height=p(58))
        head.pack(fill="x", padx=p(12))
        head.pack_propagate(False)
        self.label(head, "票面预览", 17, INK, True).pack(side="left", padx=p(4))
        self.open_button = self.button(head, "打开原件", self.open_pdf, "open", size=13)
        self.open_button.pack(side="right")
        self.preview = tk.Canvas(
            parent, bg="#edf2f5", width=1, height=1, bd=0, highlightthickness=0
        )
        self.preview.pack(expand=True, fill="both", padx=p(10))
        self.preview.bind("<Configure>", self.schedule_preview)
        self.preview.bind("<Double-1>", lambda e: self.open_pdf() if not self.busy else None)
        self.preview.bind("<MouseWheel>", lambda e: self.turn(-1 if e.delta > 0 else 1))
        bar = tk.Frame(parent, bg=WHITE, height=p(48))
        bar.pack(fill="x", padx=p(14))
        bar.pack_propagate(False)
        self.prev = self.button(
            bar, "", lambda: self.turn(-1), "left", width=30, height=30, size=12
        )
        self.next = self.button(
            bar, "", lambda: self.turn(1), "right", width=30, height=30, size=12
        )
        self.next.pack(side="right")
        self.page_info = self.label(bar, "", 13, SUB)
        self.page_info.pack(side="right", padx=p(5))
        self.prev.pack(side="right")
        self.paper = self.label(bar, "", 13, SUB)
        self.paper.pack(side="left", padx=p(3))
        tk.Frame(parent, height=1, bg=LINE).pack(fill="x", padx=p(13))
        names = tk.Frame(parent, bg=WHITE)
        names.pack(fill="x", padx=p(17), pady=(p(11), p(14)))
        self.source_label = self.label(names, "", 13, SUB, anchor="w", justify="left")
        self.source_label.pack(fill="x")
        self.target_label = self.label(names, "", 14, INK, True, anchor="w", justify="left")
        self.target_label.pack(fill="x", pady=(p(5), 0))
        names.bind(
            "<Configure>", lambda e: self.target_label.configure(wraplength=max(100, e.width - 3))
        )

    def drop(self, paths):
        if self.busy or self.root.grab_current():
            return
        pdfs = [
            v
            for v in paths
            if Path(v).is_dir() or Path(v).suffix.lower() in IMAGE_EXTENSIONS | {".pdf"}
        ]
        if pdfs:
            self.load(pdfs)
        else:
            self.status.set("请选择 PDF、截图或文件夹。")

    def index(self):
        return self.selected

    def ask_name(self, item):
        p = self.px
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title("修改命名预览")
        dialog.transient(self.root)
        dialog.configure(bg=WHITE)
        dialog.resizable(False, False)
        content = tk.Frame(dialog, bg=WHITE, padx=p(24), pady=p(22))
        content.pack(fill="both")
        self.label(content, "文件名称", 17, INK, True).pack(anchor="w")
        self.label(content, str(item.path), 13, SUB, justify="left", wraplength=p(450)).pack(
            anchor="w", pady=(p(8), p(16))
        )
        box = tk.Frame(content, bg=WHITE, highlightbackground=TEAL, highlightthickness=1)
        box.pack(fill="x")
        entry = tk.Entry(
            box,
            width=38,
            font=face(p(15)),
            fg=INK,
            bd=0,
            highlightthickness=0,
            selectbackground="#bde9de",
            selectforeground=INK,
            insertbackground=TEAL,
        )
        entry.insert(0, item.proposal or item.path.stem)
        entry.pack(side="left", padx=p(10), pady=p(10), fill="x", expand=True)
        self.label(box, ".pdf", 14, SUB).pack(side="right", padx=(0, p(12)))
        actions = tk.Frame(content, bg=WHITE)
        actions.pack(fill="x", pady=(p(20), 0))
        result = None

        def save():
            nonlocal result
            result = entry.get()
            dialog.destroy()

        Button(actions, p, "应用名称", save, kind="primary", width=110).pack(side="right")
        Button(actions, p, "取消", dialog.destroy, kind="border", width=82).pack(
            side="right", padx=p(10)
        )
        dialog.bind("<Return>", lambda e: save())
        dialog.bind("<Escape>", lambda e: dialog.destroy())
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")
        dialog.deiconify()
        dialog.grab_set()
        entry.selection_range(0, "end")
        entry.focus_set()
        self.root.wait_window(dialog)
        return result

    def update_count(self):
        picked = [i for i in self.items if i.enabled]
        pages = len(picked) if self.first.get() else sum(i.pages for i in picked)
        self.summary.set(f"已选 {len(picked)} 份    ·    合并后 {pages} 页")
        p = self.px
        c = self.only
        c.delete("all")
        tick(c, p(5), p(11), p(16), self.first.get())
        c.create_text(p(30), p(19), anchor="w", text="每份仅首页", fill=TEXT, font=face(p(14)))
        if c.focus_get() == c:
            rounded(c, 1, 1, p(122), p(36), p(6), "", TEAL)
        self.number.configure(text=str(len(self.items)))
        self.export_button.enable(bool(picked) and not self.busy)
        self.rename_button.enable(not self.busy and any(a != b for a, b in self.targets.items()))
        self.paint_layout()

    def draw(self, index=None):
        p = self.px
        self.targets = allocate(self.items)
        if not self.items:
            self.selected = None
            self.workspace.pack_forget()
            self.header_actions.pack_forget()
            self.proof_button.pack_forget()
            self.welcome.pack(expand=True, fill="both", padx=p(24), pady=p(23))
            self.table.delete("all")
            self.preview.delete("all")
            self.photo = None
            return
        self.welcome.pack_forget()
        self.proof_button.pack(side="right", padx=(p(10), 0))
        self.header_actions.pack(side="right")
        self.workspace.pack(expand=True, fill="both")
        self.selected = min(index or 0, len(self.items) - 1)
        self.page = 0
        self.update_count()
        self.resize_table()
        self.root.after_idle(self.reveal)
        self.schedule_preview()

    def resize_table(self, event=None):
        if not self.items:
            return
        h = self.table.winfo_height()
        total = self.row_height * len(self.items)
        if total > h:
            self.scroll.pack(side="right", fill="y")
        else:
            self.scroll.pack_forget()
        self.table.configure(scrollregion=(0, 0, 1, max(h, total)), yscrollincrement=1)
        self.paint_table()

    def paint_table(self):
        c = self.table
        w = c.winfo_width()
        if w < 100 or not self.items:
            return
        p = self.px
        rh = self.row_height
        start = p(76)
        state = w - p(61)
        pages = state - p(81)
        target = start + int((pages - p(31) - start) * 0.415)
        self.heading.delete("all")
        head = self.heading
        active = sum(i.enabled for i in self.items)
        readable = sum(not i.locked for i in self.items)
        tick(head, p(17), p(13), p(15), active == readable and active > 0, 0 < active < readable)
        for x, title, anchor in [
            (p(49), "原文件名", "w"),
            (target, "命名预览", "w"),
            (pages, "页数", "center"),
            (state, "状态", "center"),
        ]:
            head.create_text(x, p(20), anchor=anchor, text=title, font=face(p(13), True), fill=SUB)
        c.delete("all")
        top = max(0, int(c.canvasy(0) // rh))
        end = min(len(self.items), top + int(c.winfo_height() // rh) + 2)
        for k in range(top, end):
            i = self.items[k]
            y = k * rh
            mid = y + rh / 2
            if self.selected == k:
                c.create_rectangle(0, y, w, y + rh, fill="#e8f7f2", outline="")
                c.create_rectangle(0, y, p(3), y + rh, fill=TEAL, outline="")
            c.create_line(p(15), y + rh - 1, w - p(15), y + rh - 1, fill="#eaf0f2")
            tick(c, p(17), mid - p(8), p(15), i.enabled, disabled=i.locked)
            x = p(50)
            rounded(c, x, mid - p(12), p(18), p(24), p(3), WHITE, "#e89f9f")
            rounded(c, x - p(2), mid - p(3), p(22), p(11), p(2), "#d85856")
            c.create_text(
                x + p(9), mid + p(2), text="PDF", fill=WHITE, font=face(p(8), True, "Segoe UI")
            )
            font = face(p(14))
            name = truncate(i.path.name, font, target - start - p(15))
            c.create_text(
                start, mid, anchor="w", text=name, font=font, fill=TEXT if i.enabled else SUB
            )
            dest = self.targets.get(i.path)
            proposed = dest.name if dest else (i.proposal + ".pdf" if i.proposal else "—")
            available = pages - p(26) - target
            if font.measure(proposed) > available:
                small = face(p(13))
                parts = proposed.rsplit(" ", 1)
                if len(parts) == 1 or small.measure(parts[0]) > available:
                    cut = proposed.find("（")
                    if cut < 1 or small.measure(proposed[:cut]) > available:
                        cut = len(truncate(proposed, small, available)) - 1
                    parts = (proposed[:cut], proposed[cut:])
                proposed = "\n".join(truncate(part, small, available) for part in parts)
                font = small
            c.create_text(
                target, mid, anchor="w", text=proposed, fill=INK if i.enabled else SUB, font=font
            )
            c.create_text(pages, mid, text=str(i.pages or "—"), font=font, fill=SUB)
            fg, bg = TEAL, "#d9f4e9"
            if i.status in ("需手填", "待确认", "扫描识别"):
                fg, bg = "#986116", "#fff0d3"
            if not i.enabled:
                fg, bg = ("#6a7985", "#eef1f4") if not i.locked else ("#b64139", "#ffebe9")
            label = face(p(12))
            bw = label.measure(i.status) + p(25)
            rounded(c, state - bw / 2, mid - p(12), bw, p(24), p(12), bg)
            c.create_oval(
                state - bw / 2 + p(8),
                mid - p(2.5),
                state - bw / 2 + p(13),
                mid + p(2.5),
                fill=fg,
                outline="",
            )
            c.create_text(state + p(5), mid, text=i.status, font=label, fill=fg)

    def scroll_to(self, *args):
        if args[0] == "scroll" and args[2] == "units":
            self.table.yview_scroll(int(args[1]) * self.row_height, "units")
        else:
            self.table.yview(*args)
        self.paint_table()

    def wheel(self, e):
        self.scroll_to("scroll", -1 if e.delta > 0 else 1, "units")

    def reveal(self):
        if self.selected is None:
            return
        h = self.table.winfo_height()
        if h < 2:
            return
        y = self.table.canvasy(0)
        rh = self.row_height
        top = self.selected * rh
        if self.selected == 0:
            self.table.yview_moveto(0)
        elif top < y or top + rh > y + h:
            where = top if top < y else top + rh - h
            self.table.yview_moveto(max(0, where) / (len(self.items) * rh))
        self.paint_table()

    def navigate(self, delta):
        if self.items and not self.busy:
            self.select(max(0, min(len(self.items) - 1, self.selected + delta)))

    def select(self, k):
        self.selected = k
        self.page = 0
        self.reveal()
        self.schedule_preview()

    def header_click(self, event=None):
        if not self.busy and (event is None or event.x < self.px(48)):
            self.toggle_all()

    def click(self, e):
        if self.busy:
            return
        self.table.focus_set()
        k = int(self.table.canvasy(e.y) // self.row_height)
        if 0 <= k < len(self.items):
            if e.x < self.px(48):
                self.toggle(k)
            else:
                self.select(k)

    def double(self, e):
        if e.x >= self.px(48) and not self.busy:
            k = int(self.table.canvasy(e.y) // self.row_height)
            if 0 <= k < len(self.items):
                self.select(k)
                self.edit()

    def turn(self, delta):
        if self.busy or self.selected is None:
            return
        if 0 <= self.page + delta < self.items[self.selected].pages:
            self.page += delta
            self.schedule_preview()

    def schedule_preview(self, event=None):
        if self.preview_task:
            self.root.after_cancel(self.preview_task)
        self.preview_task = self.root.after(65, self.show_preview)

    def show_preview(self):
        self.preview_task = None
        if self.busy or self.selected is None:
            return
        i = self.items[self.selected]
        self.up.enable(self.selected > 0)
        self.down.enable(self.selected < len(self.items) - 1)
        self.edit_button.enable(not i.locked)
        self.open_button.enable(i.path.exists())
        self.prev.enable(self.page > 0)
        self.next.enable(self.page + 1 < i.pages)
        self.page_info.configure(text=f"{self.page + 1} / {i.pages}" if i.pages else "—")
        c = self.preview
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        p = self.px
        dest = self.targets.get(i.path)
        self.source_label.configure(
            text=truncate(i.path.parent.name + "  /  " + i.path.name, face(p(13)), w - p(15))
        )
        self.target_label.configure(
            text=dest.name if dest else (i.note or "未选用，可双击单据修改名称")
        )
        self.paper.configure(text="")
        if i.locked or min(w, h) < 20:
            return
        try:
            with pdf.open(i.path) as doc:
                page = doc[self.page]
                factor = max(
                    0.01, min((w - p(32)) / page.rect.width, (h - p(32)) / page.rect.height)
                )
                pix = page.get_pixmap(matrix=pdf.Matrix(factor, factor), alpha=False)
                self.photo = tk.PhotoImage(data=pix.tobytes("ppm"), format="ppm")
                x, y = (w - pix.width) // 2, (h - pix.height) // 2
                c.create_rectangle(
                    x - 1, y - 1, x + pix.width + 1, y + pix.height + 2, fill="#d3dce1", outline=""
                )
                c.create_image(x, y, image=self.photo, anchor="nw")
                a, b = round(page.rect.width * 25.4 / 72), round(page.rect.height * 25.4 / 72)
                self.paper.configure(text=f"{'横向' if a > b else '纵向'}    {a} × {b} mm")
        except Exception as exc:
            self.target_label.configure(text=str(exc))
