"""Review screenshot assignments before exporting the selected invoices to Word."""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from widgets import Button, face, WHITE, BASE, INK, TEAL, TEXT, SUB, LINE, accept_files
from receipts import pdf
from proofs import bills_for, groups, images_in, match_proofs, signature
from proof_word import write_docx


class EvidenceWindow:
    def __init__(self, desk):
        self.desk = desk
        self.p = desk.px
        p = self.p
        self.bills = bills_for(desk.items)
        if not self.bills:
            messagebox.showinfo(
                "报销凭证",
                "请先在清单中勾选需要配图的发票。报销单和打车行程单无需配图。",
                parent=desk.root,
            )
            return
        self.win = win = tk.Toplevel(desk.root)
        win.title("报销凭证  ·  ReceiptDesk")
        win.configure(bg=BASE)
        win.transient(desk.root)
        w = min(p(1140), win.winfo_screenwidth() - p(42))
        h = min(p(755), win.winfo_screenheight() - p(86))
        win.geometry(
            f"{w}x{h}+{max(0, (win.winfo_screenwidth() - w) // 2)}+{max(0, (win.winfo_screenheight() - h) // 2 - p(15))}"
        )
        win.minsize(min(w, p(940)), min(h, p(540)))
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.grab_set()
        self.busy = False
        self.shots = []
        self.task = None
        self.photo = None
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.buttons = []
        self.note = tk.StringVar()
        self.count = tk.StringVar()
        self.only_pending = tk.BooleanVar(value=False)
        self.names = [f"{i + 1:02}  {bill.title}" for i, bill in enumerate(self.bills)]
        top = tk.Frame(win, bg=WHITE, padx=p(20), pady=p(14))
        top.pack(fill="x")
        desk.label(top, "报销凭证", 20, INK, True).pack(side="left")
        desk.label(top, f"  {len(self.bills)} 张发票", 14, SUB).pack(side="left")
        self.button(top, "添加截图", self.files, "add", "primary").pack(side="right")
        self.button(top, "截图文件夹", self.folder, "folder", "border").pack(
            side="right", padx=p(10)
        )
        tk.Frame(win, bg=LINE, height=1).pack(fill="x")
        foot = tk.Frame(win, bg=WHITE, padx=p(20), pady=p(14))
        foot.pack(side="bottom", fill="x")
        self.export_button = self.button(foot, "导出 Word", self.export, "document", "primary")
        self.export_button.pack(side="right")
        self.cancel = Button(foot, p, "停止识别", self.stop.set, kind="border")
        desk.label(foot, "", 14, INK, True, textvariable=self.count).pack(side="left")
        desk.label(foot, "横向 A4   ·   按发票分页", 13, SUB).pack(side="right", padx=p(18))
        body = tk.Frame(win, bg=BASE)
        body.pack(expand=True, fill="both", padx=p(18), pady=p(16))
        body.grid_columnconfigure(0, weight=65, uniform="panes")
        body.grid_columnconfigure(1, weight=35, uniform="panes")
        body.grid_rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=WHITE, padx=p(14), pady=p(10))
        left.grid(row=0, column=0, sticky="nsew", padx=(0, p(7)))
        right = tk.Frame(body, bg=WHITE, padx=p(12), pady=p(10))
        right.grid(row=0, column=1, sticky="nsew", padx=(p(7), 0))
        header = tk.Frame(left, bg=WHITE)
        header.pack(fill="x", pady=(0, p(9)))
        desk.label(header, "截图匹配", 16, INK, True).pack(side="left")
        self.filter = tk.Checkbutton(
            header,
            text="只看待确认",
            bg=WHITE,
            activebackground=WHITE,
            fg=TEXT,
            font=face(p(13)),
            variable=self.only_pending,
            command=self.refresh,
        )
        self.filter.pack(side="right")
        bottom = tk.Frame(left, bg=WHITE)
        bottom.pack(side="bottom", fill="x", pady=(p(12), 0))
        self.note_label = desk.label(
            bottom,
            "",
            13,
            TEAL,
            textvariable=self.note,
            anchor="w",
            justify="left",
            wraplength=p(550),
        )
        self.note_label.pack(fill="x", pady=(0, p(9)))
        line = tk.Frame(bottom, bg=WHITE)
        line.pack(fill="x")
        self.skip = self.button(line, "忽略", self.ignore, "close", "plain")
        self.skip.pack(side="right")
        self.accept = self.button(line, "确认关联", self.assign, "check", "outline")
        self.accept.pack(side="right", padx=p(7))
        self.kind = ttk.Combobox(
            line, state="readonly", width=5, values=("订单", "支付", "其他"), font=face(p(14))
        )
        self.kind.pack(side="left", ipady=p(4))
        self.kind.bind("<<ComboboxSelected>>", self.change_kind)
        self.combo = ttk.Combobox(
            line, state="readonly", values=self.names, font=face(p(14)), width=15
        )
        self.combo.pack(side="left", expand=True, fill="x", ipady=p(4), padx=(p(7), 0))
        self.combo.bind("<<ComboboxSelected>>", self.unsaved)
        self.combo.bind("<Return>", lambda e: self.assign())
        for combo in (self.combo, self.kind):
            combo.bind("<MouseWheel>", lambda e: "break")
        table = tk.Frame(left, bg=WHITE)
        table.pack(fill="both", expand=True)
        style = ttk.Style(win)
        style.configure(
            "Proof.Treeview",
            rowheight=p(40),
            font=face(p(13)),
            fieldbackground=WHITE,
            background=WHITE,
            foreground=TEXT,
            borderwidth=0,
        )
        style.configure(
            "Proof.Treeview.Heading", font=face(p(13), True), foreground=TEXT, padding=p(6)
        )
        style.map(
            "Proof.Treeview",
            background=[("selected", "#cfeee5")],
            foreground=[("selected", "#0f5046")],
        )
        self.tree = ttk.Treeview(
            table,
            columns=("photo", "kind", "target", "state"),
            show="headings",
            selectmode="browse",
            style="Proof.Treeview",
        )
        for key, label, width, expand in [
            ("photo", "截图", 148, True),
            ("kind", "类型", 62, False),
            ("target", "对应发票", 178, True),
            ("state", "状态", 84, False),
        ]:
            self.tree.heading(key, text=label, anchor="w")
            self.tree.column(key, width=p(width), minwidth=p(45), stretch=expand)
        scroll = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(expand=True, fill="both")
        self.tree.tag_configure("pending", foreground="#925610", background="#fff8e9")
        self.tree.tag_configure("skip", foreground="#8896a0")
        self.tree.bind("<<TreeviewSelect>>", self.select)
        self.tree.bind("<Double-1>", lambda e: self.open_file())
        head = tk.Frame(right, bg=WHITE)
        head.pack(fill="x", pady=(0, p(6)))
        desk.label(head, "凭证预览", 16, INK, True).pack(side="left")
        self.button(head, "原图", self.open_file, "open", "plain").pack(side="right")
        self.button(head, "看发票", self.open_bill, "document", "plain").pack(side="right")
        self.preview = tk.Canvas(right, bg=BASE, bd=0, highlightthickness=0, width=1, height=1)
        self.preview.pack(fill="both", expand=True)
        self.preview.bind("<Configure>", self.schedule)
        self.preview.bind("<Double-1>", lambda e: self.open_file())
        self.filename = desk.label(
            right, "", 12, SUB, anchor="w", justify="left", wraplength=p(290)
        )
        self.filename.pack(fill="x", pady=(p(8), 0))
        win.update_idletasks()
        try:
            accept_files(win, self.add)
        except (OSError, ValueError, AttributeError):
            pass
        self.refresh()
        if desk.pictures:
            self.add([path for path in desk.pictures if path.is_file()])

    def button(self, parent, title, command, icon, kind):
        button = Button(parent, self.p, title, command, icon, kind, size=13)
        self.buttons.append(button)
        return button

    def close(self):
        if self.busy:
            self.stop.set()
            return
        if self.task:
            self.win.after_cancel(self.task)
        self.win.destroy()

    def files(self):
        paths = filedialog.askopenfilenames(
            parent=self.win,
            title="选择支付或订单截图",
            filetypes=[("截图", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff")],
        )
        if paths:
            self.add(paths)

    def folder(self):
        path = filedialog.askdirectory(parent=self.win, title="选择包含凭证截图的文件夹")
        if path:
            self.add([path])

    def add(self, paths):
        if self.busy:
            return
        try:
            candidates = images_in(paths)
            existing = {s.path: s.stamp for s in self.shots}
            changed = any(existing.get(v) != signature(v) for v in candidates)
        except OSError as exc:
            messagebox.showerror("请检查截图", str(exc), parent=self.win)
            return
        if not changed:
            self.note.set("没有新的图片。可添加 PNG 或 JPG 格式的截图。")
            return
        # Re-evaluate shared order numbers across separate imports, reusing the OCR cache.
        combined = list(dict.fromkeys([v for v in existing if v.is_file()] + candidates))

        def read():
            def progress(n, total):
                self.events.put(("progress", f"正在本机识别截图   {n} / {total}"))

            photos = match_proofs(
                self.bills, combined, progress, self.desk.ocr_cache, self.stop, self.desk.links
            )
            return photos

        self.run(read, "read")

    def run(self, job, action):
        self.busy = True
        self.stop.clear()
        for b in self.buttons:
            b.enable(False)
        self.filter.configure(state="disabled")
        self.combo.configure(state="disabled")
        self.kind.configure(state="disabled")
        if action == "read":
            self.cancel.pack(side="right", padx=self.p(10))
        self.note.set("正在识别…" if action == "read" else "正在生成横向 A4 文档…")

        def worker():
            try:
                self.events.put((action, job()))
            except Exception as exc:
                self.events.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.win.after(75, self.poll)

    def poll(self):
        while not self.events.empty():
            action, value = self.events.get()
            if action == "progress":
                self.note.set(value)
                continue
            self.busy = False
            self.cancel.pack_forget()
            self.filter.configure(state="normal")
            for button in self.buttons:
                button.enable(True)
            if action == "read":
                self.shots = value
                self.desk.pictures = dict.fromkeys(s.path for s in value)
            self.refresh()
            if action == "error":
                messagebox.showinfo("报销凭证", value, parent=self.win)
            elif action == "save":
                count, pages = value
                messagebox.showinfo(
                    "导出完成",
                    f"已导出 {count} 张截图，共 {pages} 页。\n{self.dest}",
                    parent=self.win,
                )
            return
        self.win.after(75, self.poll)

    def current(self):
        ids = self.tree.selection()
        return self.shots[int(ids[0])] if ids else None

    def refresh(self, preferred=None):
        self.tree.delete(*self.tree.get_children())
        used = set()
        pending = 0
        count = 0
        for k, s in enumerate(self.shots):
            if s.ignored or s.broken:
                state, tag = "忽略" if s.ignored else "读取失败", "skip"
            elif s.assigned is None:
                state, tag = "待确认", "pending"
                pending += 1
            else:
                count += 1
                used.add(s.assigned)
                state, tag = "已确认" if s.manual else "已匹配", ""
            if self.only_pending.get() and tag != "pending":
                continue
            name = self.names[s.assigned] if s.assigned is not None else "—"
            self.tree.insert(
                "", "end", iid=str(k), values=(s.path.name, s.kind or "—", name, state), tags=(tag,)
            )
        self.count.set(
            f"已配图 {len(used)} / {len(self.bills)} 张发票    ·    {count} 张截图    ·    待确认 {pending} 张"
        )
        self.export_button.enable(bool(count))
        rows = self.tree.get_children()
        if rows:
            target = str(preferred) if str(preferred) in rows else rows[0]
            self.tree.selection_set(target)
            self.tree.see(target)
        self.select()

    def select(self, event=None):
        if self.busy:
            return
        self.export_button.enable(any(p.assigned is not None for p in self.shots))
        s = self.current()
        edit = bool(s and not s.broken)
        self.accept.enable(edit)
        self.skip.enable(edit)
        self.combo.configure(state="readonly" if edit else "disabled")
        self.kind.configure(state="readonly" if edit else "disabled")
        self.combo.set("")
        self.kind.set("")
        if s:
            self.note.set(s.reason or "请选择对应发票，再确认关联。")
            self.filename.configure(text=f"{s.path.parent.name} / {s.path.name}")
            self.kind.set(s.kind)
            index = s.assigned if s.assigned is not None else s.hint
            if index is not None:
                self.combo.current(index)
                if s.assigned is None and not s.ignored:
                    self.note.set(s.reason + "。下方为候选发票。")
            elif edit:
                self.combo.set("选择对应发票")
        else:
            self.note.set("请添加订单或支付截图。" if not self.shots else "没有待确认的截图。")
            self.filename.configure(text="")
        self.schedule()

    def schedule(self, event=None):
        if self.task:
            self.win.after_cancel(self.task)
        self.task = self.win.after(65, self.show)

    def show(self):
        self.task = None
        c = self.preview
        c.delete("all")
        s = self.current()
        if not s or s.broken or self.busy:
            return
        try:
            with pdf.open(s.path) as doc:
                page = doc[0]
                w, h = c.winfo_width(), c.winfo_height()
                scale = max(0.01, min((w - 14) / page.rect.width, (h - 14) / page.rect.height))
                self.photo = tk.PhotoImage(
                    data=page.get_pixmap(matrix=pdf.Matrix(scale, scale), alpha=False).tobytes(
                        "ppm"
                    ),
                    format="ppm",
                )
                c.create_image(w // 2, h // 2, image=self.photo)
        except Exception:
            self.note.set("无法预览，请检查原图。")

    def open_file(self):
        if self.current() and not self.busy:
            self.open_path(self.current().path)

    def open_bill(self):
        if self.combo.current() >= 0:
            self.open_path(self.bills[self.combo.current()].item.path)
        else:
            self.note.set("请先在下方选择发票。")

    def open_path(self, path):
        try:
            os.startfile(path)
        except OSError as exc:
            messagebox.showerror("无法打开", str(exc), parent=self.win)

    def remember(self, s):
        item = self.bills[s.assigned].item if s.assigned is not None else None
        self.desk.links[(s.path, s.stamp)] = (item, s.kind, s.ignored)
        self.refresh(self.tree.selection()[0])

    def assign(self):
        s = self.current()
        if not s or self.busy or s.broken:
            return
        if self.combo.current() < 0:
            self.note.set("请先选择对应发票。")
            return
        s.assigned = self.combo.current()
        s.kind = self.kind.get()
        s.manual = True
        s.ignored = False
        s.reason = "手动指定"
        self.remember(s)

    def ignore(self):
        s = self.current()
        if not s or self.busy:
            return
        s.assigned = None
        s.ignored = True
        s.reason = "已忽略，选择发票并确认可重新纳入"
        self.remember(s)

    def change_kind(self, event):
        s = self.current()
        if s:
            self.unsaved(event)

    def unsaved(self, event):
        self.note.set("请点击「确认关联」保存选择。切换截图会取消本次修改。")
        self.export_button.enable(False)

    def export(self):
        try:
            grouped = groups(self.bills, self.shots)
        except Exception as exc:
            messagebox.showerror("请检查发票", str(exc), parent=self.win)
            return
        pending = sum(s.assigned is None and not s.ignored for s in self.shots)
        missing = len(self.bills) - len(grouped)
        if not grouped:
            return
        if pending or missing:
            if not messagebox.askokcancel(
                "核对导出范围",
                f"还有 {pending} 张截图未关联，{missing} 张发票没有配图。只导出已配图的 {len(grouped)} 张发票？",
                parent=self.win,
            ):
                return
        dest = filedialog.asksaveasfilename(
            parent=self.win,
            title="保存报销凭证",
            initialdir=str(self.desk.start_dir),
            initialfile="报销凭证.docx",
            filetypes=[("Word 文档", "*.docx")],
            defaultextension=".docx",
            confirmoverwrite=False,
        )
        if dest:
            self.dest = dest
            self.run(lambda: write_docx(grouped, dest), "save")
