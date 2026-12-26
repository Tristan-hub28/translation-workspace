import json
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from translation_workspace.network import LOOPBACK, SIGNED_SHORTCUT, LocalService
from translation_workspace.store import Store


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "workspace.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.db.close())
        self.service = LocalService(self.store, LOOPBACK, ports=(0,), poll_timeout=0.5)
        self.addCleanup(lambda: self.service.stop())

    def request(self, path, data=None, token=None, headers=None):
        headers = dict(headers or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if data is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(data).encode("utf-8")
        request = Request(self.service.url + path, data, headers)
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as exc:
            response = exc
        with response:
            raw = response.read()
            result = json.loads(raw) if response.headers.get_content_type() == "application/json" else raw
            return response.status, result

    def pair(self):
        self.store.start_pairing()
        status, result = self.request("api/pair", {"code": self.store.device_status()["code"]})
        self.assertEqual(status, 200)
        return result["token"]

    def test_pairing_auth_and_revoke(self):
        task = self.store.create("私有原文")
        self.assertEqual(self.request("api/state")[0], 401)
        self.assertEqual(self.request("api/tasks/" + task["id"])[0], 401)
        self.assertNotIn("私有原文".encode(), self.request("")[1])
        self.assertEqual(self.request("", headers={"Host": "example.org"})[0], 403)
        self.assertEqual(self.request("api/pair", {"code": "00000000"},
                                      headers={"Origin": "http://example.org"})[0], 403)
        self.assertEqual(self.request("api/pair", {"code": "00000000"})[0], 403)
        token = self.pair()
        self.assertEqual(self.request("api/state", token=token)[0], 200)
        self.assertEqual(self.request("api/pair", {"code": "00000000"})[0], 403)
        self.store.disconnect()
        self.assertEqual(self.request("api/state", token=token)[0], 401)

    def test_signed_shortcut_download(self):
        with urlopen(self.service.url + "shortcut-download", timeout=3) as response:
            self.assertEqual(response.headers.get_content_type(), "application/octet-stream")
            self.assertEqual(response.headers.get_filename(), "Translation Workspace.shortcut")
            body = response.read()
        self.assertTrue(body.startswith(b"AEA1"))
        self.assertEqual(body, SIGNED_SHORTCUT.read_bytes())

    def test_live_delivery_idempotent_completion_and_restart(self):
        token = self.pair()
        _, empty = self.request("api/state", token=token)
        self.assertEqual(empty["pending"], [])
        source = "  第一段：课程数据 🧪\n\n第二段 <tag> ＆ café"
        translation = "  First paragraph 🧪\n\nSecond paragraph: café."
        started = threading.Event()
        with ThreadPoolExecutor() as pool:
            def poll():
                started.set()
                return self.request("api/state?cursor=" + empty["cursor"], token=token)
            listening = pool.submit(poll)
            self.assertTrue(started.wait(2))
            task = self.store.create(source)
            status, state = listening.result()
            self.assertEqual(status, 200)
            self.assertEqual(state["pending"][0]["id"], task["id"])
        path = "api/tasks/" + task["id"]
        self.assertEqual(self.request(path, token=token)[1]["source"], source)
        status, completed = self.request(path, {"translation": translation}, token)
        self.assertEqual(status, 200)
        self.assertEqual(completed["translation"], translation)
        self.store.complete(task["id"], "Edited on Windows.")
        self.service.stop()
        self.store.db.close()
        self.store = Store(self.path)
        self.service = LocalService(self.store, LOOPBACK, ports=(0,), poll_timeout=0.5)
        status, replay = self.request(path, {"translation": translation}, token)
        self.assertEqual(status, 200)
        self.assertEqual(replay["completed_at"], completed["completed_at"])
        self.assertEqual(replay["translation"], "Edited on Windows.")
        self.assertEqual(self.request(path, {"translation": "Different"}, token)[0], 409)
        self.assertEqual(self.store.history("edited")[0]["source"], source)
        self.assertEqual(self.store.latest_completed()["id"], task["id"])
        self.store.delete(task["id"])
        self.assertEqual(self.request(path, {"translation": translation}, token)[0], 404)
        self.assertEqual(self.store.history("课程数据"), [])

    def test_retranslation_and_concurrent_duplicate_submission(self):
        token = self.pair()
        old = self.store.create_completed("文章", "Edited earlier.")
        new = self.store.create(old["source"])
        path = "api/tasks/" + new["id"]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.request(path, {"translation": "Article"}, token), range(6)))
        self.assertTrue(all(status == 200 for status, _ in results))
        self.assertEqual(len({result["completed_at"] for _, result in results}), 1)
        self.assertEqual(len(self.store.history()), 2)
        self.assertEqual(self.store.task(old["id"])["translation"], "Edited earlier.")
        self.assertEqual(self.request("api/state", token=token)[1]["pending"], [])

    def test_text_validation_and_saved_settings(self):
        token = self.pair()
        item = self.store.create("课程")
        path = "api/tasks/" + item["id"]
        for value in ("", " \n\t", "null\0byte", "x" * 100_001, 42):
            self.assertEqual(self.request(path, {"translation": value}, token)[0], 400)
        self.assertIsNone(self.store.task(item["id"])["completed_at"])
        self.store.save_settings({"theme": "dark", "copy_hotkey": "Ctrl+Shift+F9"})
        reopened = Store(self.path)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.settings()["theme"], "dark")
        self.assertEqual(reopened.settings()["copy_hotkey"], "Ctrl+Shift+F9")

    def setup_shortcut(self):
        browser = self.pair()
        self.store.save_settings({"auto_translate": True})
        status, credentials = self.request("api/shortcut/setup", {}, browser)
        self.assertEqual(status, 200)
        return browser, credentials["token"]

    def test_shortcut_switch_scopes_credentials_and_preserves_manual_mode(self):
        browser = self.pair()
        self.assertFalse(self.store.settings()["auto_translate"])
        original = self.store.create("手动原文")
        self.assertEqual(original["status"], "manual")
        self.assertEqual(self.request("api/shortcut/setup", {}, browser)[0], 409)
        self.store.save_settings({"auto_translate": True})
        _, credentials = self.request("api/shortcut/setup", {}, browser)
        secret = credentials["token"]
        self.assertEqual(self.request("api/state", token=secret)[0], 401)
        self.assertEqual(self.request("api/shortcut/setup", {}, secret)[0], 401)
        self.assertEqual(self.request("api/shortcut/claim", {}, browser)[0], 401)
        self.assertEqual(self.request("api/shortcut/claim", {}, None)[0], 401)
        self.assertEqual(self.request("api/shortcut/claim", {"task_id": original["id"]}, secret),
                         (200, {"status": "empty"}))
        self.assertEqual(self.request("api/shortcut/claim", {}, secret), (200, {"status": "empty"}))
        manual = self.request("api/tasks/" + original["id"], {"translation": "Manual result."}, browser)
        self.assertEqual(manual[1]["status"], "completed")
        self.store.save_settings({"auto_translate": False})
        self.assertEqual(self.request("api/shortcut/claim", {}, secret), (200, {"status": "disabled"}))
        self.assertEqual(self.store.create("手动模式")["status"], "manual")
        self.store.disconnect()
        self.assertEqual(self.request("api/shortcut/claim", {}, secret)[0], 401)

    def test_shortcut_claim_and_first_completion_are_atomic(self):
        browser, secret = self.setup_shortcut()
        chosen = self.store.create("所选原文\n\n标点 🧪")
        newer = self.store.create("另一条原文")
        self.assertEqual(chosen["status"], "waiting")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.request(
                "api/shortcut/claim", {"task_id": chosen["id"]}, secret)[1], range(4)))
        claimed = [item for item in results if item["status"] == "claimed"]
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]["source"], chosen["source"])
        self.assertEqual(self.store.task(chosen["id"])["status"], "running")
        self.assertEqual(self.store.task(newer["id"])["status"], "waiting")
        params = {"id": chosen["id"], "attempt": claimed[0]["attempt"], "translation": "Paragraph\n\nTwo 🧪."}
        self.assertEqual(self.request("api/shortcut/result", params, secret), (200, {"status": "completed"}))
        saved = self.store.task(chosen["id"])
        self.assertEqual(saved["source"], chosen["source"])
        self.assertEqual(saved["translation"], params["translation"])
        self.assertEqual(self.request("api/shortcut/result", params | {"translation": "Later"}, secret)[1]["status"],
                         "completed")
        self.assertEqual(self.store.task(chosen["id"]), saved)

        result = self.request("api/shortcut/claim", {"task_id": "latest"}, secret)[1]
        self.assertEqual(result["id"], newer["id"])
        self.store.save_settings({"auto_translate": False})
        self.request("api/tasks/" + newer["id"], {"translation": "Finished manually."}, browser)
        self.assertEqual(self.request("api/shortcut/result", {
            "id": newer["id"], "attempt": result["attempt"], "translation": "Late automatic result."
        }, secret)[1]["status"], "completed")
        self.assertEqual(self.store.task(newer["id"])["translation"], "Finished manually.")

    def test_shortcut_timeout_retry_failure_and_rotation(self):
        browser, secret = self.setup_shortcut()
        task_id = self.store.create("等待回传")["id"]
        with patch("translation_workspace.store.time.time", return_value=100):
            first = self.request("api/shortcut/claim", {}, secret)[1]
        with patch("translation_workspace.store.time.time", return_value=300):
            self.store.expire_shortcuts()
        self.assertEqual(self.store.task(task_id)["status"], "failed")
        self.assertEqual(self.request("api/shortcut/claim", {}, secret)[1]["status"], "empty")
        retry = self.request("api/shortcut/claim", {"task_id": task_id}, secret)[1]
        stale = {"id": task_id, "attempt": first["attempt"], "translation": "Old result"}
        self.assertEqual(self.request("api/shortcut/result", stale, secret)[1]["status"], "stale")
        self.assertEqual(self.request("api/shortcut/result",
                                      {"id": task_id, "attempt": retry["attempt"], "translation": ""},
                                      secret)[1]["status"], "failed")
        self.assertEqual(self.store.task(task_id)["status"], "failed")
        self.request("api/shortcut/claim", {"task_id": task_id}, secret)
        second_key = self.request("api/shortcut/setup", {}, browser)[1]["token"]
        self.assertEqual(self.store.task(task_id)["status"], "failed")
        self.assertEqual(self.request("api/shortcut/claim", {}, secret)[0], 401)
        result = self.request("api/shortcut/claim", {"task_id": task_id}, second_key)[1]
        self.assertEqual(result["status"], "claimed")
        self.service.stop()
        self.store.db.close()
        self.store = Store(self.path)
        self.service = LocalService(self.store, LOOPBACK, ports=(0,), poll_timeout=0.5)
        self.assertEqual(self.request("api/shortcut/result",
                                      {"id": task_id, "attempt": result["attempt"], "translation": "Recovered"},
                                      second_key)[1]["status"], "completed")


class MigrationTests(unittest.TestCase):
    def test_v1_history_and_preferences_are_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "workspace.sqlite3"
            old = sqlite3.connect(path)
            old.executescript("""
                CREATE TABLE tasks (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
                    source TEXT NOT NULL, translation TEXT NOT NULL DEFAULT '',
                    received_text TEXT, created_at TEXT NOT NULL, completed_at TEXT
                );
                CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO settings VALUES ('theme','"dark"');
                INSERT INTO tasks(id, source, translation, created_at, completed_at)
                    VALUES ('earlier', '原文', 'Existing translation', '2025-06-01', '2025-06-01');
                INSERT INTO tasks(id, source, created_at)
                    VALUES ('unfinished', '旧待译文本', '2025-06-02');
            """)
            old.close()
            upgraded = Store(path)
            try:
                self.assertFalse(upgraded.settings()["auto_translate"])
                self.assertEqual(upgraded.settings()["theme"], "dark")
                self.assertEqual(upgraded.task("earlier")["translation"], "Existing translation")
                self.assertEqual(upgraded.task("earlier")["status"], "completed")
                self.assertEqual(upgraded.task("unfinished")["status"], "manual")
            finally:
                upgraded.db.close()


if __name__ == "__main__":
    unittest.main()
