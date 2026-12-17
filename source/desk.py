import argparse
import ctypes
import os
from pathlib import Path
import sys
import threading
import traceback

from receipts import LAYOUTS, allocate, collect, inspect, merge, rename, valid_stem
from proofs import images_in, IMAGE_EXTENSIONS

ACTIONS = {
    "预览": "preview",
    "命名": "rename",
    "重命名": "rename",
    "合并": "merge",
    "凭证": "proofs",
    "proofs": "proofs",
    "preview": "preview",
    "rename": "rename",
    "merge": "merge",
}


def cli(args):
    for stream in (sys.stdout, sys.stderr):
        if stream and not stream.isatty():
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        prog="报销助手",
        description="预览、命名及合并本地报销 PDF，导出凭证 Word。直接双击可打开窗口。",
    )
    parser.add_argument("action", choices=ACTIONS, help="预览 / 命名 / 合并 / 凭证")
    parser.add_argument("inputs", nargs="+", help="PDF、文件夹（含子目录）或凭证截图")
    parser.add_argument("-o", "--output", help="合并 PDF 或凭证 Word 的输出路径")
    parser.add_argument("--first", action="store_true", help="每个文件只取首页")
    parser.add_argument(
        "--layout",
        choices=list(LAYOUTS),
        default="original",
        help="original 保留原版，auto 随原方向适配 A4，portrait 纵向，landscape 横向",
    )
    options = parser.parse_args(args)
    action = ACTIONS[options.action]
    if action != "merge" and (options.first or options.layout != "original"):
        parser.error("页数和方向选项仅用于合并 PDF。")
    if options.output and action not in ("merge", "proofs"):
        parser.error("输出路径仅用于合并 PDF 或导出凭证。")
    inputs = options.inputs
    if action == "proofs":
        inputs = [
            v for v in inputs if Path(v).is_dir() or Path(v).suffix.lower() not in IMAGE_EXTENSIONS
        ]
    entries = [i for p in collect(inputs) if (i := inspect(p)) is not None]
    entries.sort(key=lambda i: not i.form)
    targets = allocate(entries)
    for item in entries:
        if item.enabled:
            print(f"[{item.status}] {item.path}  →  {targets[item.path].name}")
        else:
            print(f"[跳过 · {item.status}] {item.path} {item.note}")
    selected = [i for i in entries if i.enabled]
    print(f"已选 {len(selected)} 份，跳过 {len(entries) - len(selected)} 份。")
    if not selected:
        print("未识别到单据，请打开窗口手动核对。")
        return 1
    if action == "rename":
        print(f"已重命名 {rename(entries)} 份。")
    elif action == "proofs":
        from proofs import bills_for, match_proofs, groups
        from proof_word import write_docx

        bills = bills_for(entries)
        pictures = images_in(options.inputs)
        if not bills or not pictures:
            raise ValueError("请同时提供发票 PDF 和订单或支付截图。")
        shots = match_proofs(bills, pictures)
        grouped = groups(bills, shots)
        for s in shots:
            target = bills[s.assigned].title if s.assigned is not None else "待确认"
            print(f"{s.path.name} → {target}  {s.reason}")
        if any(s.assigned is None for s in shots) or len(grouped) != len(bills):
            raise ValueError("还有未关联的截图或未配图的发票。请在「报销凭证」窗口核对后导出。")
        base = Path(inputs[0]).resolve()
        dest = (
            Path(options.output).resolve()
            if options.output
            else (base if base.is_dir() else base.parent) / "报销凭证.docx"
        )
        count, pages = write_docx(grouped, dest)
        print(f"已导出 {count} 张截图，共 {pages} 页，保存至 {dest}")
    elif action == "merge":
        base = Path(options.inputs[0]).resolve()
        if base.is_file():
            base = base.parent
        dest = Path(options.output).resolve() if options.output else base / "报销合并.pdf"
        pages = merge(entries, dest, options.layout, options.first)
        print(f"已合并 {pages} 页，保存至 {dest}")
    return 0


def gui(initial):
    import tkinter as tk
    from tkinter import filedialog, messagebox

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    from view import Workspace

    class Desk(Workspace):
        def evidence(self):
            from proof_view import EvidenceWindow

            try:
                EvidenceWindow(self)
            except Exception as exc:
                messagebox.showerror("报销凭证", str(exc), parent=self.root)

        def close(self):
            if self.busy:
                self.status.set("正在处理文件，请稍候再关闭。")
            else:
                self.root.destroy()

        def run(self, job, success):
            if self.busy:
                return
            self.busy = True
            for b in self.buttons:
                b.enable(False)
            self.paint_layout()

            def worker():
                try:
                    self.events.put(("ok", job()))
                except Exception as exc:
                    self.events.put(("error", str(exc)))

            def poll():
                while not self.events.empty():
                    kind, data = self.events.get()
                    if kind == "status":
                        self.status.set(data)
                        continue
                    self.busy = False
                    for b in self.buttons:
                        b.enable(True)
                    if kind == "error":
                        self.status.set("处理未完成，请检查文件或保存位置。")
                        messagebox.showerror("处理未完成", data)
                    else:
                        success(data)
                    self.update_count()
                    self.schedule_preview()
                    return
                self.root.after(65, poll)

            threading.Thread(target=worker, daemon=True).start()
            poll()

        def files(self):
            paths = filedialog.askopenfilenames(
                title="添加单据和凭证截图",
                filetypes=[
                    ("单据与截图", "*.pdf *.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                    ("PDF 文件", "*.pdf"),
                    ("截图", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"),
                ],
            )
            if paths:
                self.load(paths)

        def folder(self):
            path = filedialog.askdirectory(title="选择报销文件夹（含子文件夹）")
            if path:
                self.load([path])

        def load(self, paths):
            existing = {i.path for i in self.items}
            first = Path(paths[0]).resolve()
            self.start_dir = first if first.is_dir() else first.parent
            self.status.set("正在读取文件…")

            def scan():
                pictures = images_in(paths)
                pdf_inputs = [
                    v
                    for v in paths
                    if Path(v).is_dir() or Path(v).suffix.lower() not in IMAGE_EXTENSIONS
                ]
                fresh = [p for p in collect(pdf_inputs) if p not in existing]
                rows = []
                for n, p in enumerate(fresh, 1):
                    self.events.put(("status", f"正在识别 {n} / {len(fresh)}    {p.name}"))
                    row = inspect(p)
                    if row:
                        rows.append(row)
                return rows, pictures

            def loaded(result):
                rows, pictures = result
                self.pictures.update(dict.fromkeys(pictures))
                self.items.extend(rows)
                self.items.sort(key=lambda i: not i.form)
                self.draw(0)
                if self.items:
                    self.table.focus_set()
                self.status.set(
                    "双击修改名称，勾选要处理的单据" if rows else "未找到新的 PDF，请检查所选文件。"
                )
                if self.pictures:
                    self.status.set(
                        f"已添加 {len(self.pictures)} 张截图，"
                        + (
                            "点击「报销凭证」匹配并导出 Word。"
                            if self.items
                            else "请继续添加对应发票 PDF。"
                        )
                    )

            self.run(scan, loaded)

        def clear(self):
            self.items.clear()
            self.pictures.clear()
            self.ocr_cache.clear()
            self.links.clear()
            self.draw()
            self.status.set("")

        def toggle(self, idx):
            if self.busy or idx is None:
                return
            item = self.items[idx]
            if not item.locked:
                if not item.proposal:
                    item.proposal = item.path.stem
                item.enabled = not item.enabled
                self.draw(idx)

        def toggle_all(self):
            select = any(not i.enabled for i in self.items if not i.locked)
            for i in self.items:
                if not i.locked:
                    i.enabled = select
                    if select and not i.proposal:
                        i.proposal = i.path.stem
            self.draw(self.index())

        def move(self, delta):
            k = self.index()
            if k is None or not 0 <= k + delta < len(self.items):
                return
            self.items.insert(k + delta, self.items.pop(k))
            self.draw(k + delta)

        def edit(self):
            k = self.index()
            if self.busy or k is None or self.items[k].locked:
                return
            item = self.items[k]
            name = self.ask_name(item)
            if name is None:
                return
            name = name.strip()
            if name.lower().endswith(".pdf"):
                name = name[:-4]
            try:
                item.proposal = valid_stem(name)
            except ValueError as exc:
                messagebox.showwarning("请检查文件名", str(exc))
                return
            item.enabled = True
            item.status = "手动指定"
            self.draw(k)

        def open_pdf(self):
            k = self.index()
            if k is not None:
                try:
                    os.startfile(self.items[k].path)
                except OSError as exc:
                    messagebox.showerror("无法打开", str(exc))

        def apply(self):
            count = sum(src != dst for src, dst in allocate(self.items).items())
            if not count:
                self.status.set("当前选中的文件无需改名。")
                return
            if not messagebox.askokcancel(
                "确认重命名", f"将按预览在原文件夹内重命名 {count} 份 PDF。"
            ):
                return
            try:
                done = rename(self.items)
                self.draw(self.index())
                self.status.set(f"已重命名 {done} 份。需要合并时，请检查顺序并点击“合并为 PDF”。")
            except Exception as exc:
                messagebox.showerror("无法重命名", str(exc))

        def export(self):
            chosen = [i for i in self.items if i.enabled]
            if not chosen:
                messagebox.showinfo("合并为 PDF", "请先选择单据。")
                return
            forms = [i for i in chosen if i.form]
            name = forms[0].proposal + " 合并.pdf" if len(forms) == 1 else "报销合并.pdf"
            dest = filedialog.asksaveasfilename(
                title="另存为新的 PDF",
                initialdir=str(self.start_dir),
                initialfile=name,
                filetypes=[("PDF 文件", "*.pdf")],
                defaultextension=".pdf",
                confirmoverwrite=False,
            )
            if not dest:
                return
            mode = next(k for k, v in LAYOUTS.items() if v == self.mode.get())
            first = self.first.get()
            self.status.set("正在合并并检查页面…")

            def finish(pages):
                self.status.set(f"已合并 {len(chosen)} 份，共 {pages} 页。")
                if messagebox.askyesno("合并完成", f"已保存 {pages} 页，是否打开查看？\n\n{dest}"):
                    try:
                        os.startfile(dest)
                    except OSError as exc:
                        messagebox.showerror("无法打开", str(exc))

            self.run(lambda: merge(chosen, dest, mode, first), finish)

        def help(self):
            messagebox.showinfo(
                "使用报销助手",
                "可添加发票、行程单、截图或整个文件夹。重复添加会累积，处理下一批前可先清空列表。\n\n"
                "勾选发票，点「报销凭证」识别订单与支付截图。核对每张截图的类型和归属，选择发票后点「确认关联」，再导出横向 A4 Word。待确认和忽略的图片不参与导出。\n\n"
                "核对命名预览。双击行或按 F2 改名，首列可排除附件。确认重命名会直接更改原文件名。同名票据自动加尾号或序号。\n\n"
                "用上下方向键选择单据，Alt + 上下键调整合并顺序。报销单默认居前。每份从新页开始，可选仅首页。原始尺寸保留每页方向，A4 模式等比居中。合并文件含书签。\n\n"
                "扫描识别使用 Windows 中文 OCR。发票原件请保留，合并件用于查阅和打印。\n\n"
                "命令行示例（在程序所在文件夹）\n"
                '.\\报销助手.exe 预览 "D:\\差旅"\n'
                '.\\报销助手.exe 命名 "D:\\差旅"\n'
                '.\\报销助手.exe 合并 "D:\\差旅" --layout auto\n'
                '.\\报销助手.exe 凭证 "D:\\报销" -o "凭证.docx"\n'
                "合并可追加 --first 只取首页。凭证命令仅在发票和截图全部匹配后导出。",
            )

    root = tk.Tk()
    app = Desk(root, initial)
    app.root.mainloop()


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and (args[0] in ACTIONS or args[0].startswith("-")):
        try:
            sys.exit(cli(args))
        except Exception as exc:
            print(f"操作失败：{exc}", file=sys.stderr)
            sys.exit(1)
    try:
        gui(args)
    except Exception:
        ctypes.windll.user32.MessageBoxW(0, traceback.format_exc(), "报销助手启动失败", 16)
        sys.exit(1)
