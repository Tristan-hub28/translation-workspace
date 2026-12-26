"""Durable tasks, preferences and the single paired device."""

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


MAX_TEXT = 100_000
SHORTCUT_TIMEOUT = 180
DEFAULTS = {"theme": "system", "send_hotkey": "Ctrl+Alt+T",
            "copy_hotkey": "Ctrl+Alt+V", "adapter": "", "auto_translate": False}
TASK_LABELS = {"manual": "待翻译", "waiting": "等待翻译", "running": "翻译中",
               "completed": "翻译完成", "failed": "翻译失败"}


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def validate_text(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT
            or "\0" in value or any(0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise Problem(400, f"请输入有效文本，最多 {MAX_TEXT:,} 个字符。")
    return value


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def identifier(value):
    return (isinstance(value, str) and len(value) == 32
            and all(char in "0123456789abcdef" for char in value))


class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                id TEXT UNIQUE NOT NULL,
                source TEXT NOT NULL,
                translation TEXT NOT NULL DEFAULT '',
                received_text TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS tasks_completed ON tasks(completed_at, seq);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        # Upgrade an existing V1 database in place. Its tasks retain manual mode.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in self.db.execute("PRAGMA table_info(tasks)")}
            for name, definition in {
                "auto_state": "TEXT NOT NULL DEFAULT 'manual'",
                "auto_attempt": "TEXT",
                "auto_until": "REAL",
                "auto_error": "TEXT NOT NULL DEFAULT ''",
            }.items():
                if name not in columns:
                    self.db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {definition}")
            self.db.execute("""
                CREATE INDEX IF NOT EXISTS tasks_auto_pending ON tasks(auto_state, seq)
                WHERE completed_at IS NULL
            """)
        self.changed = threading.Condition()
        self.instance = uuid4().hex
        self.revision = 0
        self.code = ""
        self.code_until = 0
        self.attempts = 0
        self.seen_at = 0
        self.seen_ip = ""

    @contextmanager
    def transaction(self):
        with self.changed:
            with self.db:
                yield
            self.revision += 1
            self.changed.notify_all()

    def settings(self):
        with self.changed:
            options = self.db.execute("SELECT key,value FROM settings").fetchall()
            return DEFAULTS | {row["key"]: json.loads(row["value"]) for row in options
                               if row["key"] in DEFAULTS}

    def _set(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    def _setting(self, key):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else DEFAULTS.get(key)

    def save_settings(self, options):
        with self.transaction():
            for key, value in options.items():
                if key in DEFAULTS:
                    self._set(key, value)

    def start_pairing(self):
        with self.changed:
            if not self.code or time.monotonic() >= self.code_until:
                self.code = f"{secrets.randbelow(100_000_000):08}"
                self.code_until = time.monotonic() + 300
                self.attempts = 0

    def pair(self, code, ip):
        with self.transaction():
            if not self.code or time.monotonic() >= self.code_until:
                raise Problem(403, "请在电脑的设备管理中生成配对码。")
            if self.attempts >= 10:
                raise Problem(429, "尝试次数过多。请在电脑上刷新配对码。")
            self.attempts += 1
            if (not isinstance(code, str) or len(code) != 8 or not code.isascii()
                    or not secrets.compare_digest(code, self.code)):
                raise Problem(403, "配对码有误。")
            token = secrets.token_urlsafe(32)
            self._revoke_shortcut()
            self._set("device", digest(token))
            self.code = ""
            self._seen(ip)
            return token

    def refresh_code(self):
        with self.changed:
            self.code = ""
            self.start_pairing()

    def disconnect(self):
        with self.transaction():
            self.db.execute("DELETE FROM settings WHERE key='device'")
            self._revoke_shortcut()
            self.code = ""
            self.seen_at = 0
            self.seen_ip = ""

    def _seen(self, ip):
        self.seen_at, self.seen_ip = time.monotonic(), ip

    def reset_presence(self):
        with self.changed:
            self.seen_at, self.seen_ip = 0, ""

    def authorize(self, token):
        self._authorize("device", token, "配对已失效，请重新配对。")

    def _authorize(self, key, token, error):
        with self.changed:
            expected = self._setting(key)
            if (not expected or not token or len(token) != 43 or not token.isascii()
                    or not secrets.compare_digest(digest(token), expected)):
                raise Problem(401, error)

    def device_status(self):
        with self.changed:
            return {
                "paired": bool(self._setting("device")),
                "online": bool(self.seen_at and time.monotonic() - self.seen_at < 26),
                "ip": self.seen_ip,
                "code": self.code if time.monotonic() < self.code_until else "",
            }

    def create(self, source):
        source = validate_text(source)
        task_id = uuid4().hex
        with self.transaction():
            auto_state = "waiting" if self._setting("auto_translate") else "manual"
            self.db.execute("INSERT INTO tasks(id,source,created_at,auto_state) VALUES (?,?,?,?)",
                            (task_id, source, timestamp(), auto_state))
        return self.task(task_id)

    def create_completed(self, source, text):
        source, text = validate_text(source), validate_text(text)
        task_id, now = uuid4().hex, timestamp()
        with self.transaction():
            self.db.execute(
                "INSERT INTO tasks(id,source,translation,created_at,completed_at) VALUES (?,?,?,?,?)",
                (task_id, source, text, now, now))
        return self.task(task_id)

    @staticmethod
    def _task(row):
        if row is None:
            return None
        result = {key: row[key] for key in ("id", "source", "translation", "created_at", "completed_at")}
        return result | {
            "status": "completed" if row["completed_at"] else row["auto_state"],
            "error": "" if row["completed_at"] else row["auto_error"],
        }

    def task(self, task_id):
        with self.changed:
            return self._task(self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())

    def latest_completed(self):
        with self.changed:
            return self._task(self.db.execute(
                "SELECT * FROM tasks WHERE completed_at IS NOT NULL "
                "ORDER BY completed_at DESC, seq DESC LIMIT 1").fetchone())

    def history(self, query="", limit=100, offset=0):
        with self.changed:
            return [self._task(row) for row in self.db.execute(
                "SELECT * FROM tasks WHERE instr(lower(source),lower(?)) > 0 "
                "OR instr(lower(translation),lower(?)) > 0 ORDER BY seq DESC LIMIT ? OFFSET ?",
                (query, query, limit, offset))]

    def delete(self, task_id):
        with self.transaction():
            self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def complete(self, task_id, text, token=None, ip=""):
        text = validate_text(text)
        with self.transaction():
            if token is not None:
                self.authorize(token)
                self._seen(ip)
            row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise Problem(404, "这条任务已删除。")
            if token is not None and row["completed_at"]:
                if row["received_text"] == text:
                    return self._task(row)
                raise Problem(409, "这条任务已经完成。当前草稿仍保留在 iPad。")
            self.db.execute("""
                UPDATE tasks SET translation=?, completed_at=coalesce(completed_at, ?),
                    received_text=?, auto_until=NULL, auto_error='' WHERE id=?
            """, (text, timestamp(), text if token is not None else row["received_text"], task_id))
            return self.task(task_id)

    def _revoke_shortcut(self):
        self.db.execute("DELETE FROM settings WHERE key='shortcut_device'")
        self.db.execute("""
            UPDATE tasks SET auto_state='failed', auto_attempt=NULL, auto_until=NULL,
                auto_error='快捷指令的连接凭据已更新，请重新运行。'
            WHERE completed_at IS NULL AND auto_state='running'
        """)

    def setup_shortcut(self, token, ip):
        with self.transaction():
            self.authorize(token)
            if not self._setting("auto_translate"):
                raise Problem(409, "请先在 Windows 设置中打开自动翻译。")
            self._revoke_shortcut()
            shortcut_token = secrets.token_urlsafe(32)
            self._set("shortcut_device", digest(shortcut_token))
            self._seen(ip)
            return shortcut_token

    def expire_shortcuts(self):
        cutoff = time.time()
        with self.changed:
            expired = self.db.execute("""
                SELECT 1 FROM tasks WHERE auto_state='running' AND completed_at IS NULL
                AND auto_until <= ? LIMIT 1
            """, (cutoff,)).fetchone()
            if not expired:
                return
            with self.transaction():
                self.db.execute("""
                    UPDATE tasks SET auto_state='failed', auto_until=NULL,
                        auto_error='等待快捷指令回传超时。可重试或手动提交译文。'
                    WHERE auto_state='running' AND completed_at IS NULL AND auto_until <= ?
                """, (cutoff,))

    def _authorize_shortcut(self, token):
        self._authorize("shortcut_device", token, "快捷指令密钥无效。请在配对网页重新生成密钥。")

    def claim_shortcut(self, token, ip, selected):
        if selected not in (None, "", "latest") and not identifier(selected):
            raise Problem(400, "任务选择无效。")
        with self.changed:
            self._authorize_shortcut(token)
            self._seen(ip)
            if not self._setting("auto_translate"):
                return {"status": "disabled"}
            self.expire_shortcuts()
            if self.db.execute("""
                SELECT 1 FROM tasks WHERE completed_at IS NULL AND auto_state='running' LIMIT 1
            """).fetchone():
                return {"status": "busy"}
            if identifier(selected):
                row = self.db.execute("""
                    SELECT id,source FROM tasks WHERE id=? AND completed_at IS NULL
                    AND auto_state IN ('waiting','failed')
                """, (selected,)).fetchone()
            else:
                row = self.db.execute("""
                    SELECT id,source FROM tasks WHERE completed_at IS NULL AND auto_state='waiting'
                    ORDER BY seq DESC LIMIT 1
                """).fetchone()
            if not row:
                return {"status": "empty"}
            attempt = uuid4().hex
            with self.transaction():
                self.db.execute("""
                    UPDATE tasks SET auto_state='running', auto_attempt=?, auto_until=?, auto_error=''
                    WHERE id=?
                """, (attempt, time.time() + SHORTCUT_TIMEOUT, row["id"]))
            return {"status": "claimed", "id": row["id"], "attempt": attempt, "source": row["source"]}

    def finish_shortcut(self, token, ip, task_id, attempt, translation):
        if not identifier(task_id) or not identifier(attempt):
            raise Problem(400, "任务或翻译批次无效。")
        with self.transaction():
            self._authorize_shortcut(token)
            self._seen(ip)
            row = self.db.execute(
                "SELECT completed_at,auto_attempt FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row or row["auto_attempt"] != attempt:
                return {"status": "stale"}
            if row["completed_at"]:
                return {"status": "completed"}
            try:
                translation = validate_text(translation)
            except Problem:
                self.db.execute("""
                    UPDATE tasks SET auto_state='failed', auto_until=NULL,
                        auto_error='快捷指令没有返回有效译文。可重试或手动翻译。' WHERE id=?
                """, (task_id,))
                return {"status": "failed"}
            self.db.execute("""
                UPDATE tasks SET translation=?, received_text=?, completed_at=?, auto_until=NULL,
                    auto_error='' WHERE id=?
            """, (translation, translation, timestamp(), task_id))
            return {"status": "completed"}

    def remote_task(self, token, task_id, ip):
        with self.changed:
            self.authorize(token)
            self._seen(ip)
            task = self.task(task_id)
            if not task:
                raise Problem(404, "这条任务已删除。")
            return task

    def remote_state(self, token, cursor, ip, wait=18):
        with self.changed:
            self.authorize(token)
            self._seen(ip)
            if cursor == self.cursor:
                self.changed.wait_for(lambda: cursor != self.cursor, timeout=wait)
                self.authorize(token)
                self._seen(ip)
                if cursor == self.cursor:
                    return {"cursor": cursor}
            pending = self.db.execute(
                "SELECT id, substr(source,1,80) AS preview, created_at, auto_state AS status, "
                "auto_error AS error FROM tasks "
                "WHERE completed_at IS NULL ORDER BY seq DESC").fetchall()
            latest = self.db.execute("SELECT id FROM tasks ORDER BY seq DESC LIMIT 1").fetchone()
            return {"cursor": self.cursor, "pending": [dict(row) for row in pending],
                    "latest": latest["id"] if latest else None,
                    "automation_enabled": bool(self._setting("auto_translate")),
                    "shortcut_ready": bool(self._setting("shortcut_device"))}

    @property
    def cursor(self):
        return f"{self.instance}.{self.revision}"
