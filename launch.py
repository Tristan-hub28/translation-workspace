"""Start the Windows desktop app with per-user local storage."""

import logging
import os
import sys
from pathlib import Path


def main():
    if sys.platform != "win32":
        raise SystemExit("Translation Workspace requires Windows.")
    from translation_workspace import windows
    windows.enable_high_dpi()

    from tkinter import Tk, messagebox
    from translation_workspace.desktop import Desktop
    from translation_workspace.store import Store

    override = os.getenv("TRANSLATION_WORKSPACE_DATA_DIR")
    path = Path(override) if override else Path(os.environ["LOCALAPPDATA"]) / "Translation Workspace"
    root = Tk()
    root.withdraw()
    handle = windows.instance_lock()
    if not handle:
        messagebox.showinfo("翻译工作台", "程序已在运行。请从任务栏或系统托盘打开。", parent=root)
        root.destroy()
        return
    try:
        path.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=path / "workspace.log", encoding="utf-8", level=logging.WARNING,
                            format="%(asctime)s %(levelname)s %(message)s")
        app = Desktop(root, Store(path / "workspace.sqlite3"))
        root.deiconify()
        root.mainloop()
    except Exception as exc:
        logging.exception("Application failed to start")
        messagebox.showerror("翻译工作台", f"启动失败\n\n{exc}", parent=root)
    finally:
        windows.close_handle(handle)


if __name__ == "__main__":
    main()
