"""Interactive Windows smoke test. Uses only a temporary workspace database."""

import argparse
import base64
import ctypes as ct
import json
import os
import subprocess
import tempfile
import time
import tkinter as tk
from pathlib import Path
from urllib.request import Request, urlopen

from translation_workspace import windows
from translation_workspace.desktop import Desktop
from translation_workspace.store import Store


SOURCE = "课程报告第一段。\n\n第二段：café。"
TRANSLATION = "First paragraph.\n\nSecond paragraph: café."


def wait_for(root, check, reason):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        root.update()
        result = check()
        if result:
            return result
        time.sleep(0.035)
    raise AssertionError(reason() if callable(reason) else reason)


def chord(key):
    events = (windows.Input * 6)()
    for event, (code, flags) in zip(events, (
        (0x11, 0), (0x12, 0), (key, 0), (key, 2), (0x12, 2), (0x11, 2),
    )):
        event.kind = 1
        event.key = windows.KeyboardInput(code, 0, flags, 0, 0)
    assert windows.send_input(len(events), events, ct.sizeof(windows.Input)) == len(events)


def request(url, path, payload=None, token=None):
    options = {"Content-Type": "application/json"}
    if token:
        options["Authorization"] = "Bearer " + token
    data = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(url + path, data, options), timeout=3) as response:
        return json.load(response)


def word_target(directory):
    ready = directory / "word-ready.txt"
    body = """
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$doc = $null
try {
    $doc = $word.Documents.Add()
    $doc.Content.Text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('SOURCE'))
    $doc.Range(0, $doc.Content.End - 1).Select()
    $word.Visible = $true
    $word.Activate()
    [IO.File]::WriteAllText('READY', [string]$word.ActiveWindow.Hwnd)
    [Console]::ReadLine() | Out-Null
} finally {
    $discard = 0
    if ($null -ne $doc) { $doc.Close([ref]$discard) }
    if ($word.Documents.Count -eq 0) { $word.Quit([ref]$discard) }
}
"""
    source = base64.b64encode(SOURCE.replace("\n", "\r").encode("utf-8")).decode("ascii")
    command = body.replace("SOURCE", source).replace("READY", str(ready).replace("'", "''"))
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    process = subprocess.Popen(["powershell.exe", "-NoProfile", "-EncodedCommand", encoded],
                               stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    return process, ready


def editor_target(root):
    editor_window = tk.Toplevel(root)
    editor_window.title("Translation Workspace test document")
    editor = tk.Text(editor_window, height=6, width=36)
    editor.pack()
    editor.insert("1.0", SOURCE)
    editor.tag_add("sel", "1.0", "end-1c")
    editor_window.update()
    editor_window.lift()
    editor.focus_force()
    return editor_window


def restore_clipboard(ole, clipboard):
    for attempt in range(5):
        try:
            ole.OleSetClipboard(clipboard)
            if clipboard:
                ole.OleFlushClipboard()
            return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(0.1)


def run(use_word):
    # Keep the existing clipboard data object so the synthetic copy actions are temporary.
    ole = ct.OleDLL("ole32")
    ole.OleInitialize(None)
    clipboard = ct.c_void_p()
    ole.OleGetClipboard(ct.byref(clipboard))
    initial_sequence = windows.clipboard_sequence()
    try:
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            root = tk.Tk()
            store = Store(temp / "workspace.sqlite3")
            store.save_settings({"adapter": "loopback"})
            app = Desktop(root, store)
            word = None
            try:
                root.update()
                assert app.native.tray_ready, "Windows notification area was unavailable"
                assert not app.hotkey_errors, app.hotkey_errors
                app.minimize()
                root.update()
                assert root.state() == "withdrawn"
                if use_word:
                    word, ready = word_target(temp)
                    hwnd = wait_for(root, lambda: int(ready.read_text()) if ready.exists() else 0,
                                    "Word did not open the test document")
                    windows.set_foreground(hwnd)
                    wait_for(root, lambda: windows.foreground() == hwnd,
                             "The test Word document could not take the foreground")
                else:
                    editor = editor_target(root)
                    wait_for(root, lambda: not editor.focus_displayof() is None,
                             "The test editor could not take the foreground")

                chord(0x54)
                records = wait_for(root, store.history, lambda: app.status)
                sent = records[0]
                assert sent["source"].rstrip("\n") == SOURCE, repr(sent["source"])
                store.start_pairing()
                url = app.service.url
                token = request(url, "api/pair", {"code": store.device_status()["code"]})["token"]
                assert request(url, "api/tasks/" + sent["id"], token=token)["source"] == sent["source"]
                request(url, "api/tasks/" + sent["id"], {"translation": TRANSLATION}, token)
                wait_for(root, lambda: app.translation == TRANSLATION, "Desktop did not display the translation")
                before = windows.clipboard_sequence()
                chord(0x56)
                copied = wait_for(root, lambda: windows.read_clipboard(app.native.window, before, os.getpid()),
                                  "The hotkey did not copy the latest translation")
                assert copied.replace("\r\n", "\n") == TRANSLATION
                app.open(1)
                root.update()
                assert app.history.exists(sent["id"])
                app.search.set("café")
                root.update()
                app.refresh_history()
                assert app.history.exists(sent["id"])
                app.change_theme(2)
                assert app.theme == "dark"
                app.change_theme(1)
                assert app.theme == "light"
                print(f"Windows {'Word' if use_word else 'editor'}: tray, both real hotkeys, LAN round trip, history and themes passed.")
            finally:
                if word:
                    word.communicate(b"\n", timeout=12)
                try:
                    if (windows.clipboard_sequence() != initial_sequence
                            and windows.window_pid(windows.clipboard_owner()) == os.getpid()):
                        restore_clipboard(ole, clipboard)
                finally:
                    app.quit()
                    store.db.close()
    finally:
        if clipboard:
            table = ct.cast(clipboard, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
            ct.WINFUNCTYPE(ct.c_ulong, ct.c_void_p)(table[2])(clipboard)
        ole.OleUninitialize()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--word", action="store_true", help="Use a temporary Word document")
    run(parser.parse_args().word)
