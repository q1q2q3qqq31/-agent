"""Tkinter-based lightweight chat UI for the local RAG assistant.
Replaces the earlier PyQt implementation to avoid large external dependencies.
"""
import threading
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from app.agent import answer_question_with_source


class ChatWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("本地 RAG 聊天 - ThreeBody Assistant")
        self.geometry("800x600")

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # History
        self.history = ScrolledText(self, state="disabled", wrap="word")
        self.history.grid(row=0, column=0, columnspan=3, sticky="nsew", padx=8, pady=8)

        # Status
        self.status_var = tk.StringVar(value="状态：准备就绪")
        self.status_label = ttk.Label(self, textvariable=self.status_var)
        self.status_label.grid(row=1, column=0, columnspan=3, sticky="w", padx=8)

        # Only local checkbox and action buttons
        self.only_local_var = tk.BooleanVar(value=False)
        self.only_local_cb = ttk.Checkbutton(self, text="仅使用本地（阻止外网搜索）", variable=self.only_local_var)
        self.only_local_cb.grid(row=2, column=0, sticky="w", padx=8, pady=(4,8))

        self.clear_btn = ttk.Button(self, text="清空记录", command=self.on_clear)
        self.clear_btn.grid(row=2, column=1, sticky="e", padx=(0, 8), pady=(4,8))

        self.copy_btn = ttk.Button(self, text="复制最后回复", command=self.on_copy_last)
        self.copy_btn.grid(row=2, column=2, sticky="e", padx=(0, 8), pady=(4,8))

        # Input and send
        self.input_var = tk.StringVar()
        self.input_entry = ttk.Entry(self, textvariable=self.input_var)
        self.input_entry.grid(row=3, column=0, sticky="ew", padx=8, pady=(0,8))
        self.grid_columnconfigure(0, weight=1)

        self.send_btn = ttk.Button(self, text="发送", command=self.on_send)
        self.send_btn.grid(row=3, column=1, columnspan=2, sticky="e", padx=8, pady=(0,8))

        self.last_answer = ""
        self.bind('<Return>', lambda e: self.on_send())

    def append_history(self, who: str, text: str):
        self.history.configure(state="normal")
        self.history.insert(tk.END, f"{who}: {text}\n\n")
        self.history.see(tk.END)
        self.history.configure(state="disabled")

    def on_clear(self):
        self.history.configure(state="normal")
        self.history.delete("1.0", tk.END)
        self.history.configure(state="disabled")
        self.last_answer = ""
        self.status_var.set("状态：已清空聊天记录")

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

    def on_send(self):
        question = self.input_var.get().strip()
        if not question:
            return
        self.append_history("你", question)
        self.input_var.set("")
        self.status_var.set("状态：检索中...（优先本地）")
        self.send_btn.config(state="disabled")
        self.input_entry.config(state="disabled")

        prefer_local = bool(self.only_local_var.get())

        def worker():
            try:
                answer, source = answer_question_with_source(question, prefer_local_only=prefer_local)
            except Exception as e:
                answer, source = f"调用失败：{e}", "error"
            # schedule UI update
            self.after(0, lambda: self.on_answer(answer, source))

        threading.Thread(target=worker, daemon=True).start()

    def on_answer(self, answer: str, source: str):
        if source == "local":
            src_text = "本地知识库"
        elif source == "web":
            src_text = "外网搜索"
        elif source == "local_miss":
            src_text = "本地未命中"
        elif source == "blocked":
            src_text = "已拦截"
        elif source == "error":
            src_text = "错误"
        elif source == "local_fallback":
            src_text = "本地检索（回退）"
        elif source == "web_fallback":
            src_text = "外网搜索（回退）"
        else:
            src_text = source

        self.last_answer = answer
        self.append_history(f"助手（{src_text}）", answer)
        self.status_var.set(f"状态：已返回（来源：{src_text}）")
        self.send_btn.config(state="normal")
        self.input_entry.config(state="normal")
        self.input_entry.focus()


if __name__ == "__main__":
    win = ChatWindow()
    win.mainloop()
