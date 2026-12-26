"""Win32 global hotkeys, foreground copy and notification-area integration."""

import ctypes as ct
import re
import time
from collections import deque
from ctypes import wintypes as w


user = ct.WinDLL("user32", use_last_error=True)
shell = ct.WinDLL("shell32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
LRESULT = ct.c_ssize_t
WNDPROC = ct.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
TRAY_MESSAGE = 0x8001
HOTKEY_MESSAGE = 0x0312
KEY_MODIFIERS = {"Ctrl": 2, "Alt": 1, "Shift": 4}
CF_UNICODETEXT = 13


def declare(library, name, result, *arguments):
    fn = getattr(library, name)
    fn.argtypes = arguments
    fn.restype = result
    return fn


def enable_high_dpi():
    """Call before creating any windows so Windows doesn't stretch a 96-DPI bitmap."""
    if hasattr(user, "SetProcessDpiAwarenessContext"):
        set_context = declare(user, "SetProcessDpiAwarenessContext", w.BOOL, ct.c_void_p)
        if set_context(-4):  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
            return
    user.SetProcessDPIAware()


def window_dpi(root):
    if hasattr(user, "GetDpiForWindow"):
        get_dpi = declare(user, "GetDpiForWindow", w.UINT, w.HWND)
        dpi = get_dpi(root.winfo_id())
        if dpi:
            return dpi
    return round(root.winfo_fpixels("1i"))


class WindowClass(ct.Structure):
    _fields_ = [
        ("style", w.UINT), ("proc", WNDPROC), ("cls_extra", ct.c_int),
        ("win_extra", ct.c_int), ("instance", w.HINSTANCE), ("icon", w.HICON),
        ("cursor", w.HANDLE), ("brush", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR),
    ]


class NotifyIcon(ct.Structure):
    _fields_ = [
        ("size", w.DWORD), ("window", w.HWND), ("id", w.UINT), ("flags", w.UINT),
        ("callback", w.UINT), ("icon", w.HICON), ("tip", w.WCHAR * 128),
        ("state", w.DWORD), ("state_mask", w.DWORD), ("info", w.WCHAR * 256),
        ("version", w.UINT), ("title", w.WCHAR * 64), ("info_flags", w.DWORD),
        ("guid", ct.c_ubyte * 16), ("balloon_icon", w.HICON),
    ]


class KeyboardInput(ct.Structure):
    _fields_ = [("key", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", ct.c_size_t)]


class MouseInput(ct.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", ct.c_size_t)]


class InputUnion(ct.Union):
    _fields_ = [("key", KeyboardInput), ("mouse", MouseInput)]


class Input(ct.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("kind", w.DWORD), ("data", InputUnion)]


module_handle = declare(kernel, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
create_mutex = declare(kernel, "CreateMutexW", w.HANDLE, ct.c_void_p, w.BOOL, w.LPCWSTR)
close_handle = declare(kernel, "CloseHandle", w.BOOL, w.HANDLE)
register_class = declare(user, "RegisterClassW", w.ATOM, ct.POINTER(WindowClass))
create_window = declare(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR,
                        w.DWORD, ct.c_int, ct.c_int, ct.c_int, ct.c_int, w.HWND,
                        w.HMENU, w.HINSTANCE, ct.c_void_p)
destroy_window = declare(user, "DestroyWindow", w.BOOL, w.HWND)
default_proc = declare(user, "DefWindowProcW", LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
register_message = declare(user, "RegisterWindowMessageW", w.UINT, w.LPCWSTR)
register_hotkey = declare(user, "RegisterHotKey", w.BOOL, w.HWND, ct.c_int, w.UINT, w.UINT)
unregister_hotkey = declare(user, "UnregisterHotKey", w.BOOL, w.HWND, ct.c_int)
foreground = declare(user, "GetForegroundWindow", w.HWND)
process_id = declare(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, ct.POINTER(w.DWORD))
get_key_state = declare(user, "GetAsyncKeyState", w.SHORT, ct.c_int)
send_input = declare(user, "SendInput", w.UINT, w.UINT, ct.POINTER(Input), ct.c_int)
notify_icon = declare(shell, "Shell_NotifyIconW", w.BOOL, w.DWORD, ct.POINTER(NotifyIcon))
load_icon = declare(user, "LoadIconW", w.HICON, w.HINSTANCE, ct.c_void_p)
load_image = declare(user, "LoadImageW", w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT,
                     ct.c_int, ct.c_int, w.UINT)
destroy_icon = declare(user, "DestroyIcon", w.BOOL, w.HICON)
create_menu = declare(user, "CreatePopupMenu", w.HMENU)
append_menu = declare(user, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, ct.c_size_t, w.LPCWSTR)
track_menu = declare(user, "TrackPopupMenu", w.BOOL, w.HMENU, w.UINT, ct.c_int, ct.c_int,
                     ct.c_int, w.HWND, ct.c_void_p)
destroy_menu = declare(user, "DestroyMenu", w.BOOL, w.HMENU)
cursor_position = declare(user, "GetCursorPos", w.BOOL, ct.POINTER(w.POINT))
set_foreground = declare(user, "SetForegroundWindow", w.BOOL, w.HWND)
post_message = declare(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
open_clipboard = declare(user, "OpenClipboard", w.BOOL, w.HWND)
close_clipboard = declare(user, "CloseClipboard", w.BOOL)
empty_clipboard = declare(user, "EmptyClipboard", w.BOOL)
clipboard_owner = declare(user, "GetClipboardOwner", w.HWND)
clipboard_sequence = declare(user, "GetClipboardSequenceNumber", w.DWORD)
clipboard_data = declare(user, "GetClipboardData", w.HANDLE, w.UINT)
set_clipboard = declare(user, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)
global_alloc = declare(kernel, "GlobalAlloc", w.HGLOBAL, w.UINT, ct.c_size_t)
global_size = declare(kernel, "GlobalSize", ct.c_size_t, w.HGLOBAL)
global_lock = declare(kernel, "GlobalLock", ct.c_void_p, w.HGLOBAL)
global_unlock = declare(kernel, "GlobalUnlock", w.BOOL, w.HGLOBAL)
global_free = declare(kernel, "GlobalFree", w.HGLOBAL, w.HGLOBAL)


def instance_lock():
    handle = create_mutex(None, False, "Local\\TranslationWorkspace-v1")
    if not handle:
        raise ct.WinError(ct.get_last_error())
    if ct.get_last_error() == 183:
        close_handle(handle)
        return None
    return handle


def hotkey(value):
    parts = [part.strip().title() for part in value.split("+")]
    mods, key = parts[:-1], parts[-1]
    if (not mods or len(set(mods)) != len(mods) or any(mod not in KEY_MODIFIERS for mod in mods)
            or not re.fullmatch(r"[A-Z0-9]|F(?:[1-9]|1[01])", key)):
        raise ValueError("使用 Ctrl、Alt 或 Shift 加字母、数字或 F1–F11，例如 Ctrl+Alt+T。")
    normalized = "+".join([mod for mod in KEY_MODIFIERS if mod in mods] + [key])
    code = 0x6F + int(key[1:]) if len(key) > 1 else ord(key)
    return normalized, sum(KEY_MODIFIERS[mod] for mod in mods), code


def window_pid(window):
    pid = w.DWORD()
    if window:
        process_id(window, ct.byref(pid))
    return pid.value


def keys_released(key):
    return not any(get_key_state(code) & 0x8000 for code in (0x10, 0x11, 0x12, 0x5B, 0x5C, key))


def press_copy():
    keys = (Input * 4)()
    for event, (key, flags) in zip(keys, ((0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2))):
        event.kind = 1
        event.key = KeyboardInput(key, 0, flags, 0, 0)
    return send_input(len(keys), keys, ct.sizeof(Input)) == len(keys)


def read_clipboard(hwnd, before, expected_pid):
    if not open_clipboard(hwnd):
        return None
    try:
        if clipboard_sequence() == before or window_pid(clipboard_owner()) != expected_pid:
            return None
        data = clipboard_data(CF_UNICODETEXT)
        if not data:
            return None
        length = global_size(data)
        if length > 1_000_000:
            raise ValueError("选中文字过长。请缩短选区后重试。")
        pointer = global_lock(data)
        if not pointer:
            return None
        try:
            return ct.string_at(pointer, length).decode("utf-16-le", "replace").split("\0", 1)[0]
        finally:
            global_unlock(data)
    finally:
        close_clipboard()


def write_clipboard(hwnd, text):
    data = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    data = (data + "\0").encode("utf-16-le")
    handle = global_alloc(2, len(data))
    if not handle:
        raise OSError("无法分配剪贴板内存。")
    try:
        pointer = global_lock(handle)
        if not pointer:
            raise OSError("无法写入剪贴板。")
        ct.memmove(pointer, data, len(data))
        global_unlock(handle)
        for _ in range(10):
            if open_clipboard(hwnd):
                try:
                    if empty_clipboard() and set_clipboard(CF_UNICODETEXT, handle):
                        handle = None
                        return
                    break
                finally:
                    close_clipboard()
            time.sleep(.015)
        raise OSError("剪贴板暂时不可用，请重试。")
    finally:
        if handle:
            global_free(handle)


class Integration:
    def __init__(self, root, actions, icon_path):
        self.root = root
        self.actions = actions
        self.bound = {}
        self.pending = deque()
        self.closed = False
        self.tray_ready = False
        self.taskbar_created = register_message("TaskbarCreated")
        self.proc = WNDPROC(self.window_proc)
        self.instance = module_handle(None)
        name = "TranslationWorkspaceMessageWindow"
        window_class = WindowClass()
        window_class.name = name
        window_class.instance = self.instance
        window_class.proc = self.proc
        if not register_class(ct.byref(window_class)):
            raise ct.WinError(ct.get_last_error())
        self.window = create_window(0, name, "Translation Workspace", 0, 0, 0, 0, 0,
                                    None, None, self.instance, None)
        if not self.window:
            raise ct.WinError(ct.get_last_error())
        self.icon = load_image(None, str(icon_path), 1, 32, 32, 0x0010)
        self.add_tray()
        self.timer = self.root.after(25, self.dispatch_events)

    def add_tray(self):
        data = self.tray_data()
        data.flags = 1 | 2 | 4
        data.callback = TRAY_MESSAGE
        data.icon = self.icon or load_icon(None, 32512)
        data.tip = "翻译工作台"
        self.tray_ready = bool(notify_icon(0, ct.byref(data)))

    def tray_data(self):
        data = NotifyIcon()
        data.size = ct.sizeof(data)
        data.window = self.window
        data.id = 1
        return data

    def notify(self, text):
        if self.tray_ready:
            data = self.tray_data()
            data.flags = 0x10
            data.title = "翻译工作台"
            data.info = text[:125]
            data.info_flags = 1 | 0x10
            notify_icon(1, ct.byref(data))

    def bind(self, values, strict=False):
        desired = {index: hotkey(value) for index, value in enumerate(values, 1)}
        if desired[1] == desired[2]:
            raise ValueError("两个快捷键需要使用不同组合。")
        old = self.bound.copy()
        self.unbind()
        failed = []
        for index, value in desired.items():
            if register_hotkey(self.window, index, value[1] | 0x4000, value[2]):
                self.bound[index] = value
            else:
                failed.append(value[0])
        if strict and failed:
            self.unbind()
            for index, value in old.items():
                if register_hotkey(self.window, index, value[1] | 0x4000, value[2]):
                    self.bound[index] = value
            raise ValueError(f"快捷键不可用：{'、'.join(failed)}。请换一个组合。")
        return failed

    def unbind(self):
        for index in self.bound:
            unregister_hotkey(self.window, index)
        self.bound.clear()

    def window_proc(self, hwnd, msg, wp, lp):
        if msg == HOTKEY_MESSAGE:
            if wp == 1:
                current = foreground()
                key = (lp >> 16) & 0xFFFF
                self.pending.append((self.actions["send"], (current, key)))
            elif wp == 2:
                self.pending.append((self.actions["copy"], ()))
            return 0
        if msg == TRAY_MESSAGE:
            if lp == 0x0202:  # WM_RBUTTONUP
                self.pending.append((self.menu, ()))
            elif lp == 0x0203:  # WM_LBUTTONDBLCLK
                self.pending.append((self.actions["open"], ()))
            return 0
        if msg == self.taskbar_created:
            self.pending.append((self.add_tray, ()))
            return 0
        return default_proc(hwnd, msg, wp, lp)

    def dispatch_events(self):
        # Win32 can invoke the window procedure while Tcl is dispatching an event.
        # Schedule Tk work here rather than re-entering Tcl from the callback.
        try:
            while self.pending and not self.closed:
                action, args = self.pending.popleft()
                action(*args)
        finally:
            if not self.closed:
                self.timer = self.root.after(25, self.dispatch_events)

    def menu(self):
        menu = create_menu()
        if not menu:
            return
        items = ("open", "devices", "quit")
        try:
            for index, label in enumerate(("打开工作台", "设备管理", "退出程序"), 1):
                append_menu(menu, 0x0000, index, label)
            point = w.POINT()
            cursor_position(ct.byref(point))
            set_foreground(self.window)
            chosen = track_menu(menu, 0x0100 | 0x0002, point.x, point.y, 0, self.window, None)
            post_message(self.window, 0, 0, 0)
        finally:
            destroy_menu(menu)
        if 1 <= chosen <= len(items):
            self.actions[items[chosen - 1]]()

    def close(self):
        self.closed = True
        self.root.after_cancel(self.timer)
        self.unbind()
        if self.tray_ready:
            notify_icon(2, ct.byref(self.tray_data()))
        destroy_window(self.window)
        if self.icon:
            destroy_icon(self.icon)
