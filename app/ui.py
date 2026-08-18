"""Codex-style dark desktop chat UI with real conversation management.

- Left sidebar: new conversation / import / knowledge-base / local-only,
  plus a persistent conversation list (switch / delete).
- Each conversation keeps its own multi-turn history and is persisted to
  logs/conversations.json (gitignored) so it survives restarts.
- Pure Tkinter so it still packages into a single exe.
"""
import json
import threading
import uuid
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from app.agent import answer_question_with_source
from app.config import APP_DATA_DIR

CONV_PATH = APP_DATA_DIR / "logs" / "conversations.json"

# ---------- palette (Codex-like dark) ----------
BG = "#0f1012"
SIDEBAR = "#15161a"
PANEL = "#1a1c21"
INPUT_BG = "#202329"
FG = "#e6e8eb"
FG_MUTED = "#8b919a"
ACCENT = "#6ea8fe"
USER_FG = "#d6e4ff"
ASSISTANT_BUBBLE = "#1e2026"
BORDER = "#2a2d33"
BUTTON_BG = "#23262c"
BUTTON_ACTIVE = "#2f333b"
DISABLED_BG = "#1a1c21"

FONT = ("Microsoft YaHei UI", 10)
FONT_SMALL = ("Microsoft YaHei UI", 9)
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")


def _apply_dark_style(root: tk.Misc) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background=BG, foreground=FG, font=FONT)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure(
        "TButton",
        background=BUTTON_BG,
        foreground=FG,
        bordercolor=BORDER,
        borderwidth=1,
        padding=(10, 6),
        font=FONT,
    )
    style.map(
        "TButton",
        background=[("active", BUTTON_ACTIVE), ("pressed", BUTTON_ACTIVE), ("disabled", DISABLED_BG)],
        foreground=[("disabled", FG_MUTED)],
    )
    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground="#0b1220",
        borderwidth=0,
        padding=(14, 8),
        font=FONT_BOLD,
    )
    style.map("Accent.TButton", background=[("active", "#8fc0ff"), ("disabled", DISABLED_BG)])
    style.configure(
        "TCheckbutton",
        background=SIDEBAR,
        foreground=FG,
        font=FONT,
        focuscolor=SIDEBAR,
    )
    style.map("TCheckbutton", background=[("active", SIDEBAR)])
    style.configure(
        "TEntry",
        fieldbackground=INPUT_BG,
        foreground=FG,
        insertcolor=FG,
        bordercolor=BORDER,
        borderwidth=1,
        padding=8,
    )
    style.configure(
        "Treeview",
        background=INPUT_BG,
        fieldbackground=INPUT_BG,
        foreground=FG,
        rowheight=26,
        bordercolor=BORDER,
        borderwidth=0,
        font=FONT,
    )
    style.map("Treeview", background=[("selected", "#2f6ff0")], foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=BUTTON_BG, foreground=FG, relief="flat", font=FONT_BOLD)
    style.configure("TScrollbar", background=BUTTON_BG, troughcolor=BG, bordercolor=BG, arrowcolor=FG)
    return style


def _make_title(text: str, limit: int = 14) -> str:
    t = (text or "").strip().replace("\n", " ")
    return t[:limit] + ("…" if len(t) > limit else "")


class ChatWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDC 智能战略中枢 - 本地 AI 助手")
        self.geometry("1000x680")
        self.configure(bg=BG)
        self.minsize(840, 560)
        _apply_dark_style(self)

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.last_answer = ""
        self.conversations: list[dict] = []
        self.current_id: str | None = None
        self._load_conversations()

        # ---------- left sidebar ----------
        sidebar = tk.Frame(self, bg=SIDEBAR, width=220)
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_propagate(False)

        tk.Label(sidebar, text="PDC 中枢", bg=SIDEBAR, fg=FG, font=("Microsoft YaHei UI", 14, "bold")).pack(
            anchor="w", padx=16, pady=(18, 2)
        )
        tk.Label(sidebar, text="本地 AI 智能助手", bg=SIDEBAR, fg=FG_MUTED, font=FONT_SMALL).pack(
            anchor="w", padx=16, pady=(0, 14)
        )

        ttk.Button(sidebar, text="＋ 新对话", command=self.on_new_conversation).pack(
            fill="x", padx=12, pady=(0, 6)
        )
        self.import_btn = ttk.Button(sidebar, text="导入资料", command=self.on_import_kb)
        self.import_btn.pack(fill="x", padx=12, pady=(0, 6))
        self.manage_btn = ttk.Button(sidebar, text="知识库管理", command=self.on_manage_kb)
        self.manage_btn.pack(fill="x", padx=12, pady=(0, 6))

        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=12, pady=10)
        tk.Label(sidebar, text="会话", bg=SIDEBAR, fg=FG_MUTED, font=FONT_SMALL).pack(
            anchor="w", padx=16, pady=(0, 4)
        )

        self.conv_listbox = tk.Listbox(
            sidebar,
            bg=INPUT_BG,
            fg=FG,
            selectbackground=ACCENT,
            selectforeground="#0b1220",
            relief="flat",
            highlightthickness=0,
            borderwidth=0,
            font=FONT,
            activestyle="none",
            height=8,
        )
        self.conv_listbox.pack(fill="x", padx=12, pady=(0, 6))
        self.conv_listbox.bind("<<ListboxSelect>>", self.on_conversation_select)

        ttk.Button(sidebar, text="删除当前会话", command=self.on_delete_conversation).pack(
            fill="x", padx=12, pady=(0, 6)
        )

        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=12, pady=10)

        self.only_local_var = tk.BooleanVar(value=False)
        self.only_local_cb = ttk.Checkbutton(sidebar, text="仅使用本地（断外网）", variable=self.only_local_var)
        self.only_local_cb.pack(anchor="w", padx=14)

        tk.Frame(sidebar, bg=BORDER, height=1).pack(fill="x", padx=12, pady=10)

        ttk.Button(sidebar, text="复制最后回复", command=self.on_copy_last).pack(fill="x", padx=12, pady=(0, 6))

        # ---------- main area ----------
        main = tk.Frame(self, bg=BG)
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        header = tk.Frame(main, bg=PANEL, height=46)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        self.title_var = tk.StringVar(value="智能战略中枢")
        tk.Label(header, textvariable=self.title_var, bg=PANEL, fg=FG, font=("Microsoft YaHei UI", 11, "bold")).pack(
            side="left", padx=16, pady=10
        )
        self.status_var = tk.StringVar(value="状态：准备就绪")
        tk.Label(header, textvariable=self.status_var, bg=PANEL, fg=ACCENT, font=FONT_SMALL).pack(
            side="right", padx=16, pady=10
        )

        self.history = ScrolledText(
            main,
            state="disabled",
            wrap="word",
            bg=BG,
            fg=FG,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=18,
            pady=12,
            font=FONT,
            insertbackground=FG,
        )
        self.history.grid(row=1, column=0, sticky="nsew")

        self.history.tag_configure(
            "user_header", foreground=FG_MUTED, font=("Microsoft YaHei UI", 9, "bold"), justify="right", spacing1=6
        )
        self.history.tag_configure(
            "assistant_header", foreground=ACCENT, font=("Microsoft YaHei UI", 9, "bold"), spacing1=10
        )
        self.history.tag_configure(
            "user_msg", foreground=USER_FG, justify="right", lmargin1=140, lmargin2=140, spacing1=3, spacing3=6
        )
        self.history.tag_configure(
            "assistant_msg",
            background=ASSISTANT_BUBBLE,
            foreground="#eef0f3",
            lmargin1=14,
            lmargin2=14,
            rmargin=60,
            spacing1=6,
            spacing3=12,
        )
        self.history.tag_configure("error", foreground="#f87171")

        composer = tk.Frame(main, bg=BG)
        composer.grid(row=2, column=0, sticky="ew", padx=14, pady=(8, 14))
        composer.grid_columnconfigure(0, weight=1)
        self.input_var = tk.StringVar()
        self.input_entry = ttk.Entry(composer, textvariable=self.input_var)
        self.input_entry.grid(row=0, column=0, sticky="ew")
        self.send_btn = ttk.Button(composer, text="发送 ➤", style="Accent.TButton", command=self.on_send)
        self.send_btn.grid(row=0, column=1, sticky="e", padx=(8, 0))

        self.bind("<Return>", lambda e: self.on_send())

        self._refresh_conversation_list()
        self._render_current()

    # ---------- conversation persistence ----------
    def _current(self) -> dict | None:
        for c in self.conversations:
            if c["id"] == self.current_id:
                return c
        return None

    def _load_conversations(self):
        try:
            if CONV_PATH.exists():
                data = json.loads(CONV_PATH.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    self.conversations = data
        except Exception:
            self.conversations = []
        if not self.conversations:
            self.conversations = [{"id": uuid.uuid4().hex, "title": "对话 1", "turns": []}]
        self.current_id = self.conversations[0]["id"]

    def _save_conversations(self):
        try:
            CONV_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONV_PATH.write_text(
                json.dumps(self.conversations, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    def _refresh_conversation_list(self):
        self.conv_listbox.delete(0, tk.END)
        for c in self.conversations:
            self.conv_listbox.insert(tk.END, c["title"])
        if self.current_id:
            for i, c in enumerate(self.conversations):
                if c["id"] == self.current_id:
                    self.conv_listbox.selection_clear(0, tk.END)
                    self.conv_listbox.selection_set(i)
                    self.conv_listbox.see(i)
                    break

    def on_new_conversation(self):
        conv = {"id": uuid.uuid4().hex, "title": f"对话 {len(self.conversations) + 1}", "turns": []}
        self.conversations.append(conv)
        self.current_id = conv["id"]
        self.last_answer = ""
        self._save_conversations()
        self._refresh_conversation_list()
        self._render_current()
        self.status_var.set("状态：已创建新对话")

    def on_conversation_select(self, _event=None):
        sel = self.conv_listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if idx >= len(self.conversations):
            return
        conv = self.conversations[idx]
        if conv["id"] == self.current_id:
            return
        self.current_id = conv["id"]
        self._render_current()
        self.status_var.set(f"状态：已切换到「{conv['title']}」")

    def on_delete_conversation(self):
        if len(self.conversations) <= 1:
            messagebox.showwarning("删除会话", "至少保留一个会话。", parent=self)
            return
        conv = self._current()
        if conv is None:
            return
        if not messagebox.askyesno(
            "删除会话", f"确定删除会话「{conv['title']}」吗？此操作不可恢复。", parent=self
        ):
            return
        self.conversations = [c for c in self.conversations if c["id"] != conv["id"]]
        self.current_id = self.conversations[0]["id"]
        self.last_answer = ""
        self._save_conversations()
        self._refresh_conversation_list()
        self._render_current()
        self.status_var.set("状态：已删除会话")

    # ---------- history rendering ----------
    def _render_current(self):
        self.history.configure(state="normal")
        self.history.delete("1.0", tk.END)
        self.history.configure(state="disabled")
        conv = self._current()
        if conv is None:
            return
        self.title_var.set(f"智能战略中枢 · {conv['title']}")
        for turn in conv["turns"]:
            if turn["role"] == "user":
                self.append_history("你", turn["content"])
            else:
                src = turn.get("source") or "助手"
                self.append_history(f"助手（{src}）", turn["content"])

    def append_history(self, who: str, text: str):
        is_user = who == "你"
        header_tag = "user_header" if is_user else "assistant_header"
        body_tag = "user_msg" if is_user else "assistant_msg"
        self.history.configure(state="normal")
        self.history.insert(tk.END, who + "\n", header_tag)
        self.history.insert(tk.END, text + "\n\n", body_tag)
        self.history.see(tk.END)
        self.history.configure(state="disabled")

    def check_ollama(self):
        from tkinter import messagebox

        from app.runtime import ollama_ready

        if ollama_ready():
            return
        while True:
            retry = messagebox.askretrycancel(
                "未检测到 Ollama",
                "本助手依赖本机 Ollama 提供大模型服务。\n\n"
                "请先安装并启动 Ollama（https://ollama.com），并拉取模型：\n"
                "  ollama pull qwen2.5:7b\n"
                "  ollama pull nomic-embed-text\n\n"
                "点「重试」重新检测；点「取消」仍然打开（问答将不可用）。",
                parent=self,
            )
            if not retry:
                self.status_var.set("状态：未检测到 Ollama，问答功能不可用")
                return
            if ollama_ready():
                self.status_var.set("状态：Ollama 已连接")
                return

    def on_copy_last(self):
        if not self.last_answer:
            self.status_var.set("状态：没有可复制的回复")
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(self.last_answer)
            self.status_var.set("状态：已复制最后一条回复到剪贴板")
        except Exception:
            self.status_var.set("状态：复制失败，当前环境不支持剪贴板")

    # ---------- chat ----------
    def on_send(self):
        question = self.input_var.get().strip()
        if not question:
            return
        conv = self._current()
        if conv is None:
            self.on_new_conversation()
            conv = self._current()
        if not conv["turns"]:
            conv["title"] = _make_title(question)
        conv["turns"].append({"role": "user", "content": question})
        if len(conv["turns"]) > 24:
            conv["turns"] = conv["turns"][-24:]
        self._save_conversations()
        self._refresh_conversation_list()
        self.append_history("你", question)
        self.input_var.set("")
        self.status_var.set("状态：正在处理…")
        self.send_btn.config(state="disabled")
        self.input_entry.config(state="disabled")

        prefer_local = bool(self.only_local_var.get())

        def on_step(stage: str):
            self.after(0, lambda: self.status_var.set(f"状态：{stage}"))

        def worker():
            try:
                answer, source = answer_question_with_source(
                    question,
                    prefer_local_only=prefer_local,
                    on_step=on_step,
                    history=conv["turns"][-6:],
                )
            except Exception as e:
                answer, source = f"调用失败：{e}", "error"
            self.after(0, lambda: self.on_answer(answer, source))

        threading.Thread(target=worker, daemon=True).start()

    def on_answer(self, answer: str, source: str):
        src_text = {
            "local": "本地知识库",
            "web": "外网搜索",
            "model": "本地模型知识（离线）",
            "meta": "助手说明",
            "local_miss": "本地未命中",
            "blocked": "已拦截",
            "error": "错误",
            "local_fallback": "本地检索（回退）",
            "web_fallback": "外网搜索（回退）",
        }.get(source, source)
        self.last_answer = answer
        conv = self._current()
        if conv is not None:
            conv["turns"].append({"role": "assistant", "content": answer, "source": src_text})
            if len(conv["turns"]) > 24:
                conv["turns"] = conv["turns"][-24:]
            self._save_conversations()
        self.append_history(f"助手（{src_text}）", answer)
        self.status_var.set(f"状态：已返回（来源：{src_text}）")
        self.send_btn.config(state="normal")
        self.input_entry.config(state="normal")
        self.input_entry.focus()

    # ---------- knowledge import ----------
    def on_import_kb(self):
        paths = filedialog.askopenfilenames(
            title="选择要导入的知识文件",
            filetypes=[("文本文件", "*.txt *.md"), ("所有文件", "*.*")],
        )
        if not paths:
            return
        self.status_var.set("状态：正在导入资料…")
        self.import_btn.config(state="disabled")

        def worker():
            try:
                from app.ingest import import_files

                n = import_files(list(paths))
                self.after(0, lambda: self._import_done(f"导入完成：{n} 个文件已入库"))
            except Exception as e:
                self.after(0, lambda: self._import_done(f"导入失败：{e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _import_done(self, msg: str):
        self.status_var.set(f"状态：{msg}")
        self.import_btn.config(state="normal")
        messagebox.showinfo("导入资料", msg, parent=self)

    # ---------- knowledge management ----------
    def on_manage_kb(self):
        win = tk.Toplevel(self)
        win.title("知识库管理")
        win.geometry("600x440")
        win.configure(bg=BG)
        win.transient(self)

        tree = ttk.Treeview(win, columns=("source", "count"), show="headings")
        tree.heading("source", text="资料文件")
        tree.heading("count", text="片段数")
        tree.column("source", width=420)
        tree.column("count", width=90, anchor="center")
        tree.pack(fill="both", expand=True, padx=10, pady=(10, 6))

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(btns, text="删除选中资料", command=lambda: self._kb_delete(win, tree)).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(btns, text="清空重建", command=lambda: self._kb_rebuild(win, tree)).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(btns, text="刷新", command=lambda: self._kb_refresh(tree)).pack(side="left")

        self._kb_refresh(tree)

    def _kb_refresh(self, tree: ttk.Treeview):
        from app.ingest import kb_list

        for item in tree.get_children():
            tree.delete(item)
        for src, cnt in kb_list().items():
            tree.insert("", "end", values=(src, cnt))

    def _kb_delete(self, win, tree):
        sel = tree.selection()
        if not sel:
            messagebox.showwarning("知识库管理", "请先选择要删除的资料", parent=win)
            return
        source = tree.item(sel[0], "values")[0]
        if not messagebox.askyesno(
            "确认删除",
            f"确定删除「{source}」及其入库内容吗？\n（文件将移到 data/_trash/，可恢复）",
            parent=win,
        ):
            return

        def worker():
            try:
                from app.ingest import kb_delete

                n = kb_delete(source)
                win.after(0, lambda: self._kb_delete_done(win, tree, n))
            except Exception as e:
                win.after(0, lambda: messagebox.showerror("删除失败", str(e), parent=win))

        threading.Thread(target=worker, daemon=True).start()

    def _kb_delete_done(self, win, tree, n):
        self._kb_refresh(tree)
        messagebox.showinfo("删除完成", f"已删除 {n} 条片段。", parent=win)

    def _kb_rebuild(self, win, tree):
        if not messagebox.askyesno(
            "确认重建", "将清空现有知识库并按 data/ 重新构建，确定继续？", parent=win
        ):
            return

        def worker():
            try:
                from app.ingest import ingest_book

                ingest_book()
                win.after(0, lambda: self._kb_rebuild_done(win, tree))
            except Exception as e:
                win.after(0, lambda: messagebox.showerror("重建失败", str(e), parent=win))

        threading.Thread(target=worker, daemon=True).start()

    def _kb_rebuild_done(self, win, tree):
        self._kb_refresh(tree)
        messagebox.showinfo("重建完成", "知识库已重建。", parent=win)


if __name__ == "__main__":
    win = ChatWindow()
    win.mainloop()
