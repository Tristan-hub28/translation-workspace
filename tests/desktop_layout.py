"""Windows rendering checks with local fixtures, no real clipboard or global hotkeys."""
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from translation_workspace import windows
from translation_workspace.desktop import Desktop
from translation_workspace.network import LOOPBACK
from translation_workspace.store import Store


def controls(parent):
    for child in parent.winfo_children():
        yield child
        yield from controls(child)


def validate_layout(app):
    app.root.update()
    for widget in controls(app.shell):
        if isinstance(widget, tk.Label) and isinstance(widget.master, tk.Text):
            continue  # Placeholder visibility depends on editor focus and content.
        if isinstance(widget, (ttk.Button, ttk.Checkbutton, tk.Label, ttk.Entry)):
            assert widget.winfo_ismapped(), str(widget)
            assert widget.winfo_height() >= widget.winfo_reqheight() - 1, str(widget)
            if not isinstance(widget, ttk.Combobox):
                assert widget.winfo_width() >= widget.winfo_reqwidth() - 1, str(widget)
    if app.page == 0:
        for editor in (app.original, app.english):
            assert editor.winfo_height() > app.px(80)
            assert int(app.root.tk.call("font", "metrics", editor["font"], "-linespace")) >= app.px(16)
    if app.page == 2:
        entry = next(w for w in controls(app.content) if type(w) is ttk.Entry)
        assert entry.get() == app.service.url


def run():
    windows.enable_high_dpi()
    with (tempfile.TemporaryDirectory() as tmp, patch.object(windows, "Integration") as native,
          patch("translation_workspace.desktop.interfaces", return_value=[LOOPBACK])):
        native.return_value.bind.return_value = []
        db = Store(Path(tmp) / "test.sqlite3")
        db.save_settings({"adapter": "loopback", "theme": "light"})
        root = tk.Tk()
        root.withdraw()
        app = Desktop(root, db)
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        try:
            print("Native DPI:", app.px.dpi)
            root.title("Translation Workspace - Layout test")
            root.deiconify()
            root.update()
            app.original.insert("1.0", "第一段中文。\n\n第二段。")
            app.english.insert("1.0", "First paragraph.\n\nSecond paragraph.")
            app.save_translation()
            for dpi in (96, 120, 144, 192):
                with patch.object(windows, "window_dpi", return_value=dpi):
                    app.tick()
                    for theme in (1, 2):
                        app.change_theme(theme)
                        for size in ((840, 580), (1100, 700)):
                            app.set_size(*size)
                            for page in range(4):
                                app.navigate(page)
                                validate_layout(app)
                        app.automation_switch.invoke()
                        assert db.settings()["auto_translate"] == (theme == 1)
                        assert not errors, errors
                    print(f"{dpi} DPI, light and dark, minimum and regular windows passed.")
            app.navigate(0)
            assert app.original.get("1.0", "end-1c") == "第一段中文。\n\n第二段。"
            assert app.english.get("1.0", "end-1c") == "First paragraph.\n\nSecond paragraph."
            assert len(db.history()) == 1
        finally:
            app.quit()
            db.db.close()


if __name__ == "__main__":
    run()
