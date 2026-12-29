"""Tk desktop application and coordination with the local Windows service."""

import logging
import re
import time
import tkinter as tk
import webbrowser
import winreg
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

from . import VERSION, windows
from .network import LOOPBACK, LocalService, interfaces
from .qr import SIZE, matrix
from .store import Problem, TASK_LABELS
from .appearance import Card, DARK, LIGHT, Metrics, icon, install

ICON = Path(__file__).with_name("workspace.ico")
PAGES = ("中英翻译", "历史记录", "设备管理", "设置")


def local_time(value):
    return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M") if value else "—"


def preview(text):
    return " ".join(text.split())[:85]


def system_theme():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            if not winreg.QueryValueEx(key, "AppsUseLightTheme")[0]:
                return "dark"
    except OSError:
        pass
    return "light"


class Desktop:
    def __init__(self, root, store):
        self.root, self.store = root, store
        self.options = store.settings()
        self.theme = ""
        self.service = None
        self.adapter = LOOPBACK
        self.network_error = ""
        self.page = 0
        self.view_task = None
        self.source = self.translation = ""
        self.editor_ready = False
        self.history_query = ""
        self.history_offset = 0
        self.history_after = None
        self.history_selection = None
        self.capture_active = False
        self.closed = False
        self.status = ""
        self.network_check = 0
        self.last_revision = store.cursor
        completed = store.latest_completed()
        self.last_completion = completed["completed_at"] if completed else ""
        self.keep_window = False
        root.title(f"翻译工作台 · Translation Workspace v{VERSION}")
        self.px = Metrics(windows.window_dpi(root))
        self.set_size(1100, 700)
        if ICON.exists():
            root.iconbitmap(default=str(ICON))
        root.protocol("WM_DELETE_WINDOW", self.minimize)
        root.bind("<Unmap>", self.window_unmapped)
        root.report_callback_exception = self.callback_error
        self.native = windows.Integration(root, {
            "open": self.open, "devices": lambda: self.open(2), "quit": self.quit,
            "send": self.capture, "copy": self.copy_latest,
        }, ICON)
        self.hotkey_errors = self.native.bind(self.hotkeys)
        self.update_network(force=True)
        existing = store.history(limit=1)
        if existing:
            self.set_view(existing[0])
        self.draw()
        if self.hotkey_errors:
            self.set_status("快捷键被占用，请在设置中修改。")
        self.tick()

    def set_size(self, width, height):
        px = self.px
        self.root.minsize(px(840), px(580))
        if self.root.state() != "zoomed":
            self.root.geometry(f"{px(width)}x{px(height)}")

    @property
    def hotkeys(self):
        return self.options["send_hotkey"], self.options["copy_hotkey"]

    def callback_error(self, kind, value, traceback):
        logging.error("Desktop callback failed", exc_info=(kind, value, traceback))
        self.set_status("操作未完成。详情见本地日志。", notify=True)

    def update_network(self, force=False):
        self.network_check = time.monotonic() + 5
        available = interfaces()
        desired = self.options["adapter"]
        chosen = next((item for item in available if item.key == desired), available[0])
        if not force and self.service and chosen == self.adapter:
            return
        if self.service:
            self.service.stop()
            self.service = None
            self.store.reset_presence()
        self.adapter = chosen
        self.network_error = ""
        try:
            self.service = LocalService(self.store, chosen)
        except OSError:
            self.network_error = "服务无法绑定所选地址。请选择其他网络或稍后重试。"
            logging.exception("Could not start local service")
        if self.page == 2 and hasattr(self, "shell"):
            self.draw()

    def palette(self):
        setting = self.options["theme"]
        return system_theme() if setting == "system" else setting

    def draw(self):
        self.read_editors()
        self.editor_ready = False
        if self.history_after is not None:
            self.root.after_cancel(self.history_after)
            self.history_after = None
        self.theme = self.palette()
        self.colors = DARK if self.theme == "dark" else LIGHT
        c = self.colors
        self.root.configure(bg=c["bg"])
        if hasattr(self, "shell"):
            self.shell.destroy()
        self.shell = tk.Frame(self.root, bg=c["bg"])
        self.shell.pack(fill="both", expand=True)
        self.configure_widgets()

        px = self.px
        rail = ttk.Frame(self.shell, style="Rail.TFrame", padding=px((12, 15)))
        rail.pack(side="left", fill="y", padx=px((12, 6)), pady=px(12))
        rail.pack_propagate(False)
        brand = tk.Frame(rail, bg=c["rail"])
        brand.pack(fill="x", padx=px(4), pady=px((5, 24)))
        mark = ttk.Frame(brand, width=px(46), height=px(46), style="Brand.TFrame")
        mark.pack(side="left")
        glyph = icon(self.root, "translate", "#FFFFFF", px(25))
        tk.Label(mark, image=glyph, bg="#066CD6", borderwidth=0, padx=0, pady=0).place(
            relx=.5, rely=.5, anchor="center")
        self.brand_name = self.label(brand, "翻译工作台", size=14)
        tabs = []
        for index, (title, symbol) in enumerate(zip(PAGES,
                                                    ("translate", "clock", "device", "settings"))):
            tab = self.button(rail, title, lambda i=index: self.navigate(i), style="Nav.TButton")
            if self.page == index:
                tab.state(["selected"])
            tab.pack(fill="x", pady=px(1))
            tabs.append((tab, title, symbol))
        saved = ttk.Frame(rail, style="Connection.Badge.TFrame", padding=px((6, 9)))
        saved.pack(side="bottom", fill="x", padx=px(4), pady=px(4))
        self.connection_dot = self.label(saved, "●", bg=c["hover"], size=9)
        self.connection_label = self.label(saved, "", bg=c["hover"], fg=c["muted"], size=9)
        self.connection_dot.pack()
        for widget in (saved, self.connection_label, self.connection_dot):
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>", lambda _: self.navigate(2))

        main = tk.Frame(self.shell, bg=c["bg"])
        main.pack(fill="both", expand=True, padx=px((4, 13)), pady=px((22, 12)))
        header = tk.Frame(main, bg=c["bg"])
        header.pack(fill="x", padx=px((6, 2)), pady=px((0, 10)))
        if self.page == 0:
            self.button(header, "重新翻译", self.retranslate, symbol="reset").pack(side="right")
            self.button(header, "清空", lambda: self.set_view(None), symbol="clear").pack(side="right")
        elif self.page == 1:
            self.button(header, "打开", self.open_history, primary=True).pack(side="right")
        elif self.page == 2:
            self.button(header, "刷新配对码", self.new_pair_code, primary=True, symbol="reset").pack(side="right")
        else:
            self.button(header, "退出程序", self.quit).pack(side="right")
        heading = self.label(header, PAGES[self.page], size=20, anchor="w")
        heading.pack(anchor="w")
        mode = "快捷指令翻译" if self.options["auto_translate"] else "手动翻译"
        subtitle = (f"简体中文  →  英语    ·    {mode}", "搜索中文原文或英文译文",
                    "在同一局域网内连接 iPad", "外观、翻译方式与全局快捷键")[self.page]
        self.label(header, subtitle, fg=c["muted"]).pack(anchor="w", pady=px((2, 0)))
        footer = tk.Frame(main, bg=c["bg"])
        footer.pack(side="bottom", fill="x", padx=px(8), pady=px((5, 1)))
        hint = f"发送选区  {self.hotkeys[0]}      复制最新译文  {self.hotkeys[1]}" if not self.page else ""
        self.status_label = self.label(footer, self.status or hint, fg=c["muted"], size=9, anchor="w")
        self.status_label.pack(fill="x")
        self.content = tk.Frame(main, bg=c["bg"])
        self.content.pack(fill="both", expand=True)

        # Keep the editors alive during resizing so undo history and focus survive.
        previous = None
        def fit(width):
            nonlocal previous
            compact = width < px(1020)
            if compact == previous:
                return
            previous = self.compact = compact
            rail.configure(width=px(78 if compact else 202))
            heading.configure(font=px.font(28 if compact else 34, bold=True))
            if compact:
                self.brand_name.pack_forget()
                self.connection_label.pack_forget()
                self.connection_dot.pack_configure(side="top", padx=0)
            else:
                self.brand_name.pack(side="left", padx=px((7, 0)))
                self.connection_dot.pack_configure(side="left", padx=px((12, 5)))
                self.connection_label.pack(side="left")
            for i, (tab, title, symbol) in enumerate(tabs):
                img = icon(self.root, symbol, c["action"] if self.page == i else c["muted"],
                           px(19), 0 if compact else px(12))
                tab.configure(image=img, text=title, compound="image" if compact else "left",
                              padding=px((10 if compact else 17, 16)))
        fit(self.root.winfo_width())
        self.shell.bind("<Configure>", lambda e: fit(e.width))
        (self.draw_workspace, self.draw_history, self.draw_devices, self.draw_settings)[self.page]()
        self.display_connection()

    def configure_widgets(self):
        install(self.root, self.colors, self.px)
        self.root.option_add("*TCombobox*Listbox.font", self.px.font(14))
        self.root.option_add("*TCombobox*Listbox.background", self.colors["card"])
        self.root.option_add("*TCombobox*Listbox.foreground", self.colors["ink"])

    def label(self, parent, text, bg=None, fg=None, size=10, latin=False, **kwargs):
        pixels = {9: 13, 10: 14, 12: 16, 13: 18, 14: 19, 16: 23, 20: 28}[size]
        return tk.Label(parent, text=text, bg=bg or parent.cget("bg"), fg=fg or self.colors["ink"],
                        font=self.px.font(pixels, latin, bold=size >= 13), bd=0, **kwargs)

    def button(self, parent, text, command, primary=False, symbol=None, **kwargs):
        style = "Action.TButton" if primary else "TButton"
        if text in ("删除", "断开配对"):
            style = "Danger.TButton"
        if isinstance(parent, tk.Frame) and parent.cget("bg") == self.colors["bg"]:
            style = "Header." + style
        style = kwargs.pop("style", style)
        if symbol:
            kwargs["image"] = icon(self.root, symbol, "#FFFFFF" if primary else self.colors["ink"],
                                   self.px(16), self.px(7))
            kwargs["compound"] = "left"
        button = ttk.Button(parent, text=text, command=command, cursor="hand2", style=style, **kwargs)
        button.bind("<Return>", lambda event: event.widget.invoke())
        return button

    def entry(self, parent, variable):
        return ttk.Entry(parent, textvariable=variable, font=self.px.font(14))

    def navigate(self, page):
        if page == self.page:
            return
        self.page = page
        if page == 2:
            status = self.store.device_status()
            if not status["paired"]:
                self.store.start_pairing()
        self.draw()

    def open(self, page=0):
        self.keep_window = True
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.navigate(page)
        self.root.after(150, self.resume_minimize)

    def resume_minimize(self):
        self.keep_window = False

    def minimize(self):
        if self.native.tray_ready:
            self.root.withdraw()
        else:
            self.root.iconify()

    def window_unmapped(self, event):
        if (event.widget is self.root and not self.keep_window and hasattr(self, "native")
                and self.native.tray_ready and self.root.state() == "iconic"):
            self.root.after_idle(self.hide_if_iconic)

    def hide_if_iconic(self):
        if self.root.state() == "iconic":
            self.root.withdraw()

    def quit(self):
        self.closed = True
        self.native.close()
        if self.service:
            self.service.stop()
        self.root.destroy()

    def set_status(self, text, notify=False):
        self.status = text
        if hasattr(self, "status_label"):
            self.status_label.configure(text=text)
        if notify:
            self.native.notify(text)

    def display_connection(self):
        c = self.colors
        data = self.store.device_status()
        if not self.service:
            label = "服务未启动"
        elif data["online"]:
            label = "iPad 已连接"
        else:
            label = "iPad 未连接" if data["paired"] else "iPad 待配对"
        self.connection_label.configure(text=label)
        online = bool(data["online"] and self.service)
        short = "在线" if online else "离线" if data["paired"] else "配对"
        self.connection_dot.configure(fg=c["green"] if online else c["muted"],
                                      text=short if self.compact else "●")
        if self.page == 2:
            self.device_code.configure(text=data["code"] or "—")
            self.device_status.configure(text=f"连接设备  {data['ip']}" if data["online"] else label)

    def tick(self):
        if self.closed:
            return
        self.store.expire_shortcuts()
        if time.monotonic() >= self.network_check:
            self.update_network()
        dpi = windows.window_dpi(self.root)
        if dpi != self.px.dpi and self.root.state() in ("normal", "zoomed"):
            width = self.root.winfo_width() * 96 / self.px.dpi
            height = self.root.winfo_height() * 96 / self.px.dpi
            self.px = Metrics(dpi)
            self.set_size(width, height)
            self.draw()
        elif self.palette() != self.theme:
            self.draw()
        revision = self.store.cursor
        if revision != self.last_revision:
            self.last_revision = revision
            self.refresh_task()
            if self.page == 1:
                self.refresh_history()
        self.display_connection()
        self.root.after(300, self.tick)

    def read_editors(self):
        if self.editor_ready:
            self.source = self.original.get("1.0", "end-1c")
            self.translation = self.english.get("1.0", "end-1c")

    def set_view(self, task):
        self.view_task = task
        self.source = task["source"] if task else ""
        self.translation = task["translation"] if task else ""
        if self.editor_ready:
            for editor, text in ((self.original, self.source), (self.english, self.translation)):
                editor.delete("1.0", "end")
                editor.insert("1.0", text)
                editor.edit_reset()
            self.update_counts()

    def refresh_task(self):
        self.read_editors()
        latest = self.store.latest_completed()
        if latest and latest["completed_at"] > self.last_completion:
            self.set_status("已收到英文译文。", notify=True)
            self.last_completion = latest["completed_at"]
        if not self.view_task:
            return
        current = self.store.task(self.view_task["id"])
        if not current:
            self.view_task = None
        elif current != self.view_task:
            if current["status"] == "failed" and self.view_task["status"] != "failed":
                self.set_status(current["error"])
            if self.translation == self.view_task["translation"]:
                self.translation = current["translation"]
                if self.editor_ready:
                    self.english.delete("1.0", "end")
                    self.english.insert("1.0", self.translation)
            self.view_task = current
        if self.editor_ready:
            self.update_counts()

    def draw_workspace(self):
        c = self.colors
        section = tk.Frame(self.content, bg=c["bg"])
        section.pack(fill="both", expand=True, pady=self.px((0, 8)))
        for index in (0, 1):
            section.columnconfigure(index, weight=1, uniform="editor")
        section.rowconfigure(0, weight=1)
        self.original, self.source_count = self.draw_editor(section, 0, "中文原文", "ZH", self.source)
        self.english, self.english_count = self.draw_editor(section, 1, "英文译文", "EN", self.translation)
        self.editor_ready = True
        self.update_counts()

    def draw_editor(self, parent, column, title, locale, text):
        c = self.colors
        card = Card(parent, c, self.px, padding=19)
        card.grid(row=0, column=column, sticky="nsew")
        header = tk.Frame(card.inner, bg=c["card"])
        header.pack(fill="x", pady=self.px((0, 16)))
        self.label(header, title, size=13).pack(side="left")
        tag = ttk.Frame(header, style="Badge.TFrame", padding=self.px((10, 4)))
        tag.pack(side="right")
        self.label(tag, locale, bg=c["hover"], fg=c["action"], size=9, latin=True).pack()
        actions = tk.Frame(card.inner, bg=c["card"])
        actions.pack(side="bottom", fill="x", pady=self.px((8, 0)))
        if column == 0:
            self.button(actions, "发送原文", self.send_original, primary=True, symbol="send").pack(side="right")
        else:
            self.button(actions, "复制译文", self.copy_visible, primary=True, symbol="copy").pack(side="right")
            self.button(actions, "保存译文", self.save_translation).pack(side="right")
        counter = self.label(card.inner, "", fg=c["muted"], size=9, anchor="w")
        counter.pack(side="bottom", fill="x", pady=self.px((16, 0)))
        area = ttk.Frame(card.inner, style="Well.TFrame", padding=self.px((16, 12)))
        area.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(area, orient="vertical")
        def scroll_position(start, end):
            scroll.set(start, end)
            if float(start) <= 0 and float(end) >= 1:
                scroll.pack_forget()
            elif not scroll.winfo_manager():
                scroll.pack(side="right", fill="y", before=editor)
        editor = tk.Text(area, font=self.px.font(17, latin=column == 1), bg=c["input"], fg=c["ink"], wrap="word",
                         insertbackground=c["accent"], selectbackground=c["accent"],
                         selectforeground=c["accent_ink"], undo=True, padx=0, pady=0,
                         spacing2=self.px(5), spacing3=self.px(6), insertwidth=self.px(2), bd=0, highlightthickness=0,
                         yscrollcommand=scroll_position, exportselection=False)
        editor.pack(side="left", expand=True, fill="both")
        scroll.configure(command=editor.yview)
        hint = "在这里粘贴中文原文" if not column else "译文将显示在这里，也可手动粘贴"
        editor.hint = self.label(editor, hint, bg=c["input"], fg=c["faint"], size=12, padx=0, pady=0)
        editor.hint.bind("<Button-1>", lambda _: editor.focus_set())
        editor.bind("<FocusIn>", lambda _: (area.state(["focus"]), editor.hint.place_forget()))
        editor.bind("<FocusOut>", lambda _: (area.state(["!focus"]), self.show_hint(editor)))
        editor.insert("1.0", text)
        editor.edit_reset()
        editor.edit_modified(False)
        editor.bind("<<Modified>>", self.editor_modified)
        editor.bind("<Control-a>", lambda event: self.select_all(event.widget))
        editor.bind("<Button-3>", self.edit_menu)
        editor.bind("<Tab>", lambda _: self.move_focus(editor.tk_focusNext()))
        editor.bind("<Shift-Tab>", lambda _: self.move_focus(editor.tk_focusPrev()))
        return editor, counter

    @staticmethod
    def move_focus(widget):
        widget.focus_set()
        return "break"

    @staticmethod
    def show_hint(editor):
        if editor.compare("end-1c", "==", "1.0") and editor.focus_get() != editor:
            editor.hint.place(x=0, y=0)
        else:
            editor.hint.place_forget()

    @staticmethod
    def select_all(editor):
        editor.tag_add("sel", "1.0", "end-1c")
        return "break"

    def edit_menu(self, event):
        widget = event.widget
        menu = tk.Menu(widget, tearoff=False)
        for label, action in (("剪切", "<<Cut>>"), ("复制", "<<Copy>>"), ("粘贴", "<<Paste>>")):
            menu.add_command(label=label, command=lambda action=action: widget.event_generate(action))
        menu.add_command(label="全选", command=lambda: self.select_all(widget))
        menu.tk_popup(event.x_root, event.y_root)

    def editor_modified(self, event):
        if self.editor_ready and event.widget.edit_modified():
            event.widget.edit_modified(False)
            self.read_editors()
            self.update_counts()

    def update_counts(self):
        self.show_hint(self.original)
        self.show_hint(self.english)
        source_count = sum("\u3400" <= char <= "\u9fff" or "\U00020000" <= char <= "\U000323af"
                           or "\uf900" <= char <= "\ufaff" for char in self.source)
        word_count = len(re.findall(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*", self.translation))
        state = self.view_task
        label = TASK_LABELS[state["status"]] if state else "草稿"
        if state and state["source"] != self.source:
            label = "原文已修改"
        self.source_count.configure(text=f"{source_count:,} 个汉字  ·  {label}")
        self.english_count.configure(text=f"{word_count:,} 个英文单词")

    def send_original(self):
        self.read_editors()
        if self.view_task and not self.view_task["completed_at"] and self.source == self.view_task["source"]:
            self.set_status("这条原文已经发送，仍在等待译文。")
            return
        self.send_text(self.source, forced=True)

    def retranslate(self, text=None):
        self.read_editors()
        self.send_text(self.source if text is None else text, forced=True)

    def send_text(self, text, forced=False):
        self.read_editors()
        try:
            task = self.store.create(text)
        except Problem as exc:
            self.set_status(str(exc), notify=not forced)
            return
        dirty = (self.view_task and (self.source != self.view_task["source"]
                                    or self.translation != self.view_task["translation"]))
        dirty = dirty or (not self.view_task and bool(self.source or self.translation))
        if forced or not dirty:
            self.set_view(task)
        connected = self.store.device_status()["online"] and self.service
        if task["status"] == "waiting":
            message = "原文已保存，等待 iPad 快捷指令领取。"
        else:
            message = "原文已发送，等待译文。" if connected else "原文已保存，iPad 连接后可读取。"
        self.set_status(message, notify=True)

    def save_translation(self):
        self.read_editors()
        try:
            # An edited source starts a fresh history item, preserving the source seen by the iPad.
            if not self.view_task or self.source != self.view_task["source"]:
                task = self.store.create_completed(self.source, self.translation)
            else:
                task = self.store.complete(self.view_task["id"], self.translation)
        except Problem as exc:
            self.set_status(str(exc))
            return
        self.set_view(task)
        latest = self.store.latest_completed()
        if latest:
            self.last_completion = max(self.last_completion, latest["completed_at"])
        self.set_status("译文已保存。")

    def copy(self, text, notify=False):
        if not text or not text.strip():
            self.set_status("没有可复制的译文。", notify=notify)
            return
        try:
            windows.write_clipboard(self.native.window, text)
        except OSError as exc:
            self.set_status(str(exc), notify=notify)
        else:
            self.set_status("已复制到剪贴板。", notify=notify)

    def copy_visible(self):
        self.read_editors()
        self.copy(self.translation)

    def copy_latest(self):
        task = self.store.latest_completed()
        self.copy(task["translation"] if task else "", notify=True)

    def capture(self, window, key):
        if self.capture_active or not window:
            return
        self.capture_active = True
        self.wait_keys(window, key, time.monotonic() + 2)

    def fail_capture(self, text):
        self.capture_active = False
        self.set_status(text, notify=True)

    def wait_keys(self, window, key, deadline):
        if windows.foreground() != window:
            return self.fail_capture("前台窗口已切换，请重新选中文字后发送。")
        if not windows.keys_released(key):
            if time.monotonic() >= deadline:
                return self.fail_capture("请松开快捷键后重试。")
            self.root.after(24, self.wait_keys, window, key, deadline)
            return
        before = windows.clipboard_sequence()
        if not windows.press_copy():
            return self.fail_capture("无法复制选区，请在 Word 中手动复制后发送。")
        self.root.after(70, self.wait_copy, windows.window_pid(window), before, time.monotonic() + 2.3)

    def wait_copy(self, pid, before, deadline):
        try:
            text = windows.read_clipboard(self.native.window, before, pid)
        except ValueError as exc:
            return self.fail_capture(str(exc))
        if text is not None:
            self.capture_active = False
            self.send_text(text.replace("\r\n", "\n").replace("\r", "\n"))
        elif time.monotonic() < deadline:
            self.root.after(60, self.wait_copy, pid, before, deadline)
        else:
            self.fail_capture("未读取到新的选中文字。请选中正文，或手动复制后发送。")

    def draw_history(self):
        c = self.colors
        searchbar = tk.Frame(self.content, bg=c["bg"])
        searchbar.pack(fill="x", padx=self.px(8), pady=self.px((2, 10)))
        tk.Label(searchbar, bg=c["bg"], image=icon(self.root, "search", c["muted"], self.px(20))).pack(
            side="left", padx=self.px((0, 10)))
        self.search = tk.StringVar(value=self.history_query)
        ttk.Entry(searchbar, textvariable=self.search, font=self.px.font(14), style="Search.TEntry").pack(side="left", fill="x", expand=True)
        self.search.trace_add("write", self.search_changed)

        toolbar = tk.Frame(self.content, bg=c["bg"])
        toolbar.pack(side="bottom", fill="x", padx=self.px(8), pady=self.px((0, 8)))
        self.button(toolbar, "复制译文", lambda: self.history_action("copy")).pack(side="left", padx=self.px((0, 7)))
        self.button(toolbar, "重新翻译", lambda: self.history_action("retry")).pack(side="left", padx=self.px((0, 7)))
        self.button(toolbar, "删除", lambda: self.history_action("delete")).pack(side="left")
        self.next_history = self.button(toolbar, "下一页", lambda: self.turn_history(1))
        self.next_history.pack(side="right")
        self.prev_history = self.button(toolbar, "上一页", lambda: self.turn_history(-1))
        self.prev_history.pack(side="right", padx=self.px((0, 7)))
        self.history_detail = self.label(self.content, "", fg=c["muted"], anchor="w", size=9)
        self.history_detail.pack(side="bottom", fill="x", padx=self.px(24), pady=self.px((0, 8)))

        panel = Card(self.content, c, self.px, padding=24)
        panel.pack(fill="both", expand=True)
        self.history = ttk.Treeview(panel.inner, columns=("created", "state", "source", "translation"),
                                   show="headings", selectmode="browse")
        for key, label, width, stretch in (("created", "创建时间", 145, False),
                                            ("state", "状态", 80, False),
                                            ("source", "中文原文", 160, True),
                                            ("translation", "英文译文", 155, True)):
            self.history.heading(key, text=label, anchor="w")
            self.history.column(key, width=self.px(width), minwidth=self.px(50), stretch=stretch)
        scrollbar = ttk.Scrollbar(panel.inner, command=self.history.yview)
        scrollbar.pack(side="right", fill="y")
        self.history.configure(yscrollcommand=scrollbar.set)
        self.history.pack(side="left", fill="both", expand=True)
        self.history.bind("<<TreeviewSelect>>", self.history_selected)
        self.history.bind("<Double-1>", lambda event: self.open_history()
                          if self.history.identify_row(event.y) else None)
        self.empty_history = tk.Frame(panel.inner, bg=c["card"])
        tk.Label(self.empty_history, image=icon(self.root, "clock", c["action"], self.px(28)),
                 bg=c["card"]).pack()
        self.empty_title = self.label(self.empty_history, "", size=13)
        self.empty_title.pack(pady=self.px((8, 3)))
        self.empty_hint = self.label(self.empty_history, "", fg=c["muted"])
        self.empty_hint.pack()
        self.refresh_history()

    def search_changed(self, *_args):
        self.history_query = self.search.get()
        self.history_offset = 0
        self.history_selection = None
        if self.history_after is not None:
            self.root.after_cancel(self.history_after)
        self.history_after = self.root.after(160, self.refresh_history)

    def turn_history(self, direction):
        self.history_offset = max(0, self.history_offset + direction * 60)
        self.history_selection = None
        self.refresh_history()

    def refresh_history(self):
        if self.history_after is not None:
            self.root.after_cancel(self.history_after)
            self.history_after = None
        tasks = self.store.history(self.history_query.strip(), limit=61, offset=self.history_offset)
        if not tasks and self.history_offset:
            self.history_offset = max(0, self.history_offset - 60)
            tasks = self.store.history(self.history_query.strip(), limit=61, offset=self.history_offset)
        if tasks:
            self.empty_history.place_forget()
        else:
            filtered = self.history_query.strip()
            self.empty_title.configure(text="没有匹配的记录" if filtered else "还没有翻译记录")
            self.empty_hint.configure(text="试试其他关键词。" if filtered else "发送或保存的翻译会出现在这里。")
            self.empty_history.place(relx=.5, rely=.55, anchor="center")
        selected = self.history_selection
        self.history.delete(*self.history.get_children())
        for task in tasks[:60]:
            self.history.insert("", "end", iid=task["id"], values=(
                local_time(task["created_at"]), TASK_LABELS[task["status"]],
                preview(task["source"]), preview(task["translation"])))
        if selected and self.history.exists(selected):
            self.history.selection_set(selected)
            self.history.see(selected)
        self.history_selected()
        self.prev_history.configure(state="normal" if self.history_offset else "disabled")
        self.next_history.configure(state="normal" if len(tasks) > 60 else "disabled")

    def history_selected(self, _event=None):
        selection = self.history.selection()
        self.history_selection = selection[0] if selection else None
        task = self.history_task()
        if task:
            detail = f"完成时间  {local_time(task['completed_at'])}"
        else:
            detail = "选择记录以查看详情。" if self.history.get_children() else ""
        self.history_detail.configure(text=detail)

    def history_task(self):
        return self.store.task(self.history_selection) if self.history_selection else None

    def open_history(self):
        task = self.history_task()
        if task:
            self.set_view(task)
            self.navigate(0)
        else:
            self.set_status("请先选择一条历史记录。")

    def history_action(self, action):
        task = self.history_task()
        if not task:
            self.set_status("请先选择一条历史记录。")
            return
        if action == "copy":
            self.copy(task["translation"])
        elif action == "retry":
            self.retranslate(task["source"])
            self.navigate(0)
        elif messagebox.askyesno("删除记录", "永久删除这条翻译记录？", parent=self.root):
            self.store.delete(task["id"])
            self.refresh_history()
            self.set_status("已删除记录。")

    def draw_devices(self):
        c = self.colors
        card = Card(self.content, c, self.px, padding=24)
        card.pack(fill="both", expand=True)
        body = card.inner
        self.label(body, "局域网连接", size=14).pack(anchor="w")
        self.label(body, "让 iPad 与电脑连接同一 Wi‑Fi。在 iPad 扫码后用 Safari 打开。",
                   fg=c["muted"], size=9, wraplength=self.px(520), justify="left").pack(anchor="w", pady=self.px((4, 13)))
        parts = tk.Frame(body, bg=c["card"])
        parts.pack(fill="x")
        url = self.service.url if self.service else ""
        side = self.px(158)
        qr = tk.Canvas(parts, width=side, height=side, bg="white", highlightthickness=0)
        qr.pack(side="left", anchor="n", padx=self.px((0, 16)))
        if url:
            step = side // (SIZE + 8)
            quiet = (side - SIZE * step) // 2
            for y, row in enumerate(matrix(url)):
                for x, black in enumerate(row):
                    if black:
                        qr.create_rectangle(quiet + x * step, quiet + y * step,
                                            quiet + (x + 1) * step, quiet + (y + 1) * step,
                                            fill="black", width=0)
        details = tk.Frame(parts, bg=c["card"])
        details.pack(side="left", fill="x", expand=True, anchor="n")
        self.label(details, "访问地址", fg=c["muted"], size=9).pack(anchor="w")
        controls = tk.Frame(details, bg=c["card"])
        controls.pack(fill="x", pady=self.px((4, 0)))
        url_label = ttk.Entry(controls, width=16, font=self.px.font(14, latin=True))
        url_label.insert(0, url or "服务未启动")
        url_label.configure(state="readonly", takefocus=True)
        url_label.pack(side="left", fill="x", expand=True, padx=self.px((0, 8)))
        availability = "normal" if url else "disabled"
        self.button(controls, "复制地址", lambda: self.copy(url), state=availability).pack(side="left")
        self.button(controls, "浏览器打开", lambda: webbrowser.open(url), state=availability).pack(side="left")
        code_row = tk.Frame(details, bg=c["card"])
        code_row.pack(fill="x", pady=self.px((9, 0)))
        self.label(code_row, "配对码", fg=c["muted"], size=9).pack(side="left")
        self.device_code = self.label(code_row, "—", size=16, latin=True)
        self.device_code.pack(side="left", padx=self.px(9))
        self.device_status = self.label(details, "", fg=c["muted"], size=9)
        self.device_status.pack(anchor="w", pady=self.px((7, 0)))

        self.network_choices = interfaces()
        adapter_labels = ["自动选择"] + [f"{item.address}  ·  {item.name}" for item in self.network_choices]
        network_row = tk.Frame(body, bg=c["card"])
        network_row.pack(fill="x", pady=self.px((14, 0)))
        self.label(network_row, "网络接口", size=9).pack(side="left", padx=self.px((0, 7)))
        self.adapter_field = ttk.Combobox(network_row, font=self.px.font(14), values=adapter_labels, state="readonly", width=26)
        self.adapter_field.current(next((idx for idx, item in enumerate(self.network_choices, 1)
                                         if item.key == self.options["adapter"]), 0))
        self.adapter_field.pack(side="left", fill="x", expand=True, padx=self.px((0, 7)))
        self.adapter_field.bind("<<ComboboxSelected>>", self.change_adapter)
        self.button(network_row, "断开配对", self.revoke).pack(side="right")
        note = self.network_error
        if not note and self.adapter == LOOPBACK:
            note = "当前为本机测试地址，iPad 无法访问。请选择有效的 Wi‑Fi 或以太网接口。"
        if not note:
            note = "配对码 5 分钟内有效。仅在你信任的局域网使用。"
        self.label(body, note, fg=c["muted"], size=9, wraplength=self.px(530), justify="left").pack(anchor="w", pady=self.px((9, 0)))

    def new_pair_code(self):
        self.store.refresh_code()
        self.display_connection()
        self.set_status("配对码已刷新。")

    def revoke(self):
        if not self.store.device_status()["paired"]:
            self.set_status("当前没有已配对的设备。")
            return
        self.store.disconnect()
        self.display_connection()
        self.set_status("配对已撤销。")

    def change_adapter(self, _event):
        index = self.adapter_field.current()
        key = self.network_choices[index - 1].key if index > 0 else ""
        self.options["adapter"] = key
        self.store.save_settings({"adapter": key})
        self.update_network(force=True)

    def draw_settings(self):
        c = self.colors
        card = Card(self.content, c, self.px, padding=24)
        card.pack(fill="both", expand=True)
        body = card.inner
        options = tk.Frame(body, bg=c["card"])
        options.pack(fill="x", pady=self.px((0, 24)))
        appearance = tk.Frame(options, bg=c["card"])
        appearance.pack(side="left", padx=self.px((0, 48)), anchor="n")
        self.label(appearance, "外观", size=14).pack(anchor="w")
        theme = ttk.Combobox(appearance, font=self.px.font(14), state="readonly", values=("跟随系统", "浅色", "深色"), width=15)
        theme.current(("system", "light", "dark").index(self.options["theme"]))
        theme.pack(anchor="w", pady=self.px((12, 0)))
        theme.bind("<<ComboboxSelected>>", lambda _event: self.change_theme(theme.current()))
        automation = tk.BooleanVar(value=self.options["auto_translate"])
        self.label(options, "自动翻译", size=14).pack(anchor="w")
        self.automation_switch = ttk.Checkbutton(
            options, text="允许 iPad 快捷指令领取新任务", variable=automation, style="Switch.TCheckbutton",
            command=lambda: self.change_automation(automation.get()), cursor="hand2")
        self.automation_switch.pack(anchor="w", pady=self.px((8, 0)))
        self.label(options, "首次使用请在 iPad 配对网页配置快捷指令。",
                   fg=c["muted"], size=9).pack(anchor="w")
        self.label(body, "全局快捷键", size=14).pack(anchor="w")
        fields = tk.Frame(body, bg=c["card"])
        fields.pack(anchor="w", pady=self.px((8, 4)))
        send = tk.StringVar(value=self.options["send_hotkey"])
        copy = tk.StringVar(value=self.options["copy_hotkey"])
        for row, (label, variable) in enumerate((("发送选中文字", send), ("复制最新译文", copy))):
            self.label(fields, label, fg=c["muted"], anchor="w").grid(row=row, column=0, sticky="w", pady=self.px(4))
            self.entry(fields, variable).grid(row=row, column=1, padx=self.px((16, 0)), pady=self.px(6))
        hint = f"注册失败：{'、'.join(self.hotkey_errors)}" if self.hotkey_errors else "例如 Ctrl+Alt+T"
        self.label(body, hint, fg=c["muted"], size=9).pack(anchor="w", pady=self.px((1, 8)))
        actions = tk.Frame(body, bg=c["card"])
        actions.pack(fill="x")
        self.button(actions, "保存快捷键", lambda: self.change_hotkeys(send, copy), primary=True).pack(side="left")

    def change_theme(self, index):
        self.options["theme"] = ("system", "light", "dark")[index]
        self.store.save_settings({"theme": self.options["theme"]})
        self.draw()

    def change_automation(self, enabled):
        self.store.save_settings({"auto_translate": enabled})
        self.options["auto_translate"] = enabled
        self.set_status("自动翻译已开启。请在 iPad 配对网页配置快捷指令。"
                        if enabled else "自动翻译已关闭。已开始的翻译仍可回传。")

    def change_hotkeys(self, send, copy):
        try:
            keys = tuple(windows.hotkey(field.get())[0] for field in (send, copy))
            self.native.bind(keys, strict=True)
        except ValueError as exc:
            self.set_status(str(exc))
            return
        self.hotkey_errors = []
        self.options.update(send_hotkey=keys[0], copy_hotkey=keys[1])
        self.store.save_settings(self.options)
        self.set_status("全局快捷键已保存。")
        self.draw()
