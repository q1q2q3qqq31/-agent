"""Desktop launcher: seed runtime data, then open the chat window."""
from app.runtime import ensure_runtime


def main() -> None:
    ensure_runtime()
    from app.ui import ChatWindow

    win = ChatWindow()
    win.after(300, win.check_ollama)
    win.mainloop()


if __name__ == "__main__":
    main()
