"""Select a private Windows IPv4 interface and serve the paired web client."""

import ctypes as ct
import ipaddress
import json
import socket
import threading
from ctypes import wintypes as w
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .store import MAX_TEXT, Problem, identifier


WEB = Path(__file__).resolve().parent / "web"
SIGNED_SHORTCUT = WEB.parents[1] / "shortcuts" / "Translation Workspace.shortcut"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/shortcut-guide": ("SHORTCUTS.md", "text/plain"),
          "/shortcut-draft": ("SHORTCUT-DRAFT.txt", "text/plain")}
PRIVATE = tuple(ipaddress.ip_network(block) for block in
                ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16"))
PORTS = (8765, 8766, 8767, 8768, 8769)


@dataclass(frozen=True)
class Interface:
    key: str
    name: str
    address: str
    network: ipaddress.IPv4Network
    gateway: bool = False


LOOPBACK = Interface("loopback", "本机测试", "127.0.0.1", ipaddress.ip_network("127.0.0.0/8"))


class AddressList(ct.Structure):
    pass


AddressList._fields_ = [("next", ct.POINTER(AddressList)), ("address", ct.c_char * 16),
                        ("mask", ct.c_char * 16), ("context", w.DWORD)]


class AdapterInfo(ct.Structure):
    pass


# IP_ADAPTER_INFO through GatewayList. The OS reports the full allocation size.
AdapterInfo._fields_ = [
    ("next", ct.POINTER(AdapterInfo)), ("combo", w.DWORD), ("name", ct.c_char * 260),
    ("description", ct.c_char * 132), ("address_length", w.UINT),
    ("mac", ct.c_ubyte * 8), ("index", w.DWORD), ("kind", w.UINT),
    ("dhcp", w.UINT), ("current", ct.POINTER(AddressList)),
    ("addresses", AddressList), ("gateways", AddressList),
]


def interfaces():
    if not hasattr(ct, "windll"):
        return [LOOPBACK]
    get_info = ct.windll.iphlpapi.GetAdaptersInfo
    get_info.argtypes = [ct.c_void_p, ct.POINTER(w.ULONG)]
    get_info.restype = w.ULONG
    size = w.ULONG()
    if get_info(None, ct.byref(size)) != 111:
        return [LOOPBACK]
    data = ct.create_string_buffer(size.value)
    if get_info(data, ct.byref(size)):
        return [LOOPBACK]
    result = []
    adapter = ct.cast(data, ct.POINTER(AdapterInfo))
    while adapter:
        info = adapter.contents
        address = ct.pointer(info.addresses)
        while address:
            entry = address.contents
            address = entry.next
            try:
                ip = ipaddress.IPv4Address(entry.address.decode("ascii"))
                subnet = ipaddress.IPv4Network((str(ip), entry.mask.decode("ascii")), strict=False)
            except ValueError:
                continue
            if any(subnet.subnet_of(block) for block in PRIVATE):
                result.append(Interface(info.name.decode("ascii"), info.description.decode("mbcs", "replace"),
                                        str(ip), subnet, info.gateways.address not in (b"", b"0.0.0.0")))
        adapter = info.next
    return sorted(result, key=lambda item: not item.gateway) + [LOOPBACK]


class HttpServer(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 24

    def __init__(self, interface, port, store, poll_timeout):
        self.interface = interface
        self.store = store
        self.poll_timeout = poll_timeout
        self.slots = threading.BoundedSemaphore(24)
        super().__init__((interface.address, port), Handler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    @property
    def host(self):
        return f"{self.interface.address}:{self.server_port}"

    def verify_request(self, request, address):
        return ipaddress.IPv4Address(address[0]) in self.interface.network

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "TranslationWorkspace"
    sys_version = ""

    def setup(self):
        self.request.settimeout(8)
        super().setup()

    def log_message(self, *_args):
        pass

    def respond(self, status, body, mime, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime if filename else f"{mime}; charset=utf-8")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; base-uri 'none'; "
                         "form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status, data):
        self.respond(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def read_json(self):
        if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
            raise Problem(415, "需要 JSON 请求。")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_TEXT * 12 + 1024:
                raise Problem(413, "请求大小超出限制。")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError
            return data
        except (ValueError, RecursionError):
            raise Problem(400, "请求格式有误。") from None

    def dispatch(self, method):
        if self.headers.get_all("Host") != [self.server.host] or self.path.startswith("//"):
            raise Problem(403, "请使用工作台显示的局域网地址。")
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.server.host}":
            raise Problem(403, "请求来源不匹配。")
        path = urlsplit(self.path)
        if method == "GET" and path.path == "/shortcut-download":
            try:
                package = SIGNED_SHORTCUT.read_bytes()
            except FileNotFoundError:
                raise Problem(404, "找不到已签名的快捷指令文件。") from None
            return self.respond(200, package, "application/octet-stream", SIGNED_SHORTCUT.name)
        if method == "GET" and path.path in ASSETS:
            name, mime = ASSETS[path.path]
            return self.respond(200, (WEB / name).read_bytes(), mime)
        store, ip = self.server.store, self.client_address[0]
        if method == "POST" and path.path == "/api/pair":
            token = store.pair(self.read_json().get("code"), ip)
            return self.json_response(200, {"token": token})
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer":
            token = ""
        if method == "POST" and path.path == "/api/shortcut/setup":
            store.authorize(token)
            self.read_json()
            return self.json_response(200, {"token": store.setup_shortcut(token, ip)})
        if method == "POST" and path.path == "/api/shortcut/claim":
            task = store.claim_shortcut(token, ip, self.read_json().get("task_id"))
            return self.json_response(200, task)
        if method == "POST" and path.path == "/api/shortcut/result":
            data = self.read_json()
            result = store.finish_shortcut(token, ip, data.get("id"), data.get("attempt"), data.get("translation"))
            return self.json_response(200, result)
        store.authorize(token)
        if method == "GET" and path.path == "/api/state":
            cursor = parse_qs(path.query).get("cursor", [""])[0]
            return self.json_response(200, store.remote_state(token, cursor, ip, self.server.poll_timeout))
        prefix = "/api/tasks/"
        if path.path.startswith(prefix):
            task_id = path.path[len(prefix):]
            if not identifier(task_id):
                raise Problem(404, "找不到任务。")
            task = (store.remote_task(token, task_id, ip) if method == "GET" else
                    store.complete(task_id, self.read_json().get("translation"), token, ip))
            return self.json_response(200, task)
        raise Problem(404, "找不到页面。")

    def run_request(self, method):
        try:
            try:
                self.dispatch(method)
            except Problem as exc:
                self.json_response(exc.status, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ConnectionAbortedError):
            pass

    def do_GET(self):
        self.run_request("GET")

    def do_POST(self):
        self.run_request("POST")


class LocalService:
    def __init__(self, store, interface, ports=PORTS, poll_timeout=18):
        for port in ports:
            try:
                self.server = HttpServer(interface, port, store, poll_timeout)
                break
            except OSError as exc:
                last_error = exc
        else:
            raise last_error
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.1,), daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://{self.server.host}/"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
