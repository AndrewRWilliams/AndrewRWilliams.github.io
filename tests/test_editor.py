import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("local_editor", Path(__file__).resolve().parents[1] / "scripts/editor.py")
editor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(editor)


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "_projects").mkdir()
        (self.root / "_posts").mkdir()
        (self.root / "scripts").mkdir()
        (self.root / "index.md").write_text("Original")
        (self.root / "private.txt").write_text("private")
        self.built = self.root / ".preview/site"
        self.built.mkdir(parents=True)
        (self.built / "index.html").write_text("<html><body>Built site</body></html>")
        (self.built / "image.png").write_bytes(b"\x89PNG\r\n")
        self.patches = [
            patch.object(editor, "ROOT", self.root),
            patch.object(editor, "BUILD", self.built),
        ]
        for value in self.patches:
            value.start()
        self.server = editor.ThreadingHTTPServer(("127.0.0.1", 0), editor.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        for value in self.patches:
            value.stop()
        self.temp.cleanup()

    def request(self, path, data=None, token=editor.TOKEN, host=None):
        headers = {}
        if data is not None:
            headers = {"Content-Type": "application/json", "X-Editor-Token": token}
        if host:
            headers["Host"] = host
        request = Request(self.url + path, headers=headers,
                          data=json.dumps(data).encode() if data is not None else None)
        try:
            with urlopen(request) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def test_save_and_reject_stale_revision(self):
        code, body = self.request("/__editor/api/file?path=index.md")
        self.assertEqual(code, 200)
        revision = json.loads(body)["revision"]
        payload = {"path": "index.md", "content": "Edited", "revision": revision}
        self.assertEqual(self.request("/__editor/api/file", payload)[0], 200)
        self.assertEqual((self.root / "index.md").read_text(), "Edited")
        self.assertEqual(self.request("/__editor/api/file", payload)[0], 409)
        self.assertEqual((self.root / "index.md").read_text(), "Edited")

    def test_external_edit_is_not_overwritten(self):
        _, body = self.request("/__editor/api/file?path=index.md")
        revision = json.loads(body)["revision"]
        (self.root / "index.md").write_text("External change")
        code, _ = self.request("/__editor/api/file",
                              {"path": "index.md", "content": "Stale", "revision": revision})
        self.assertEqual(code, 409)
        self.assertEqual((self.root / "index.md").read_text(), "External change")

    def test_requires_editor_session_and_loopback_host(self):
        payload = {"path": "index.md", "content": "Bad", "revision": ""}
        self.assertEqual(self.request("/__editor/api/file", payload, token="wrong")[0], 403)
        self.assertEqual(self.request("/__editor/api/files", host="attacker.example")[0], 403)

    def test_private_files_and_traversal_are_not_served(self):
        for path in ("/private.txt", "/../private.txt", "/%2e%2e/private.txt",
                     "/__editor/api/file?path=../private.txt"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 404)
        payload = {"path": "../private.txt", "content": "Bad", "revision": ""}
        self.assertEqual(self.request("/__editor/api/file", payload)[0], 404)
        self.assertEqual((self.root / "private.txt").read_text(), "private")

    def test_serves_html_reload_and_binary_assets(self):
        code, body = self.request("/")
        self.assertEqual(code, 200)
        self.assertIn(b"Built site", body)
        self.assertIn(b"/__editor/api/status", body)
        self.assertEqual(self.request("/image.png"), (200, b"\x89PNG\r\n"))

    def test_build_failure_keeps_previous_preview(self):
        result = type("Result", (), {"returncode": 1, "stdout": "Liquid error", "stderr": ""})()
        def failed_build(command, **_kwargs):
            destination = Path(command[-1])
            destination.mkdir(parents=True, exist_ok=True)
            (destination / "index.html").write_text("Partial failed build")
            return result
        with patch.object(editor.subprocess, "run", side_effect=failed_build):
            editor.build()
        self.assertIn("Liquid error", editor.STATE["error"])
        self.assertIn(b"Built site", self.request("/")[1])


if __name__ == "__main__":
    unittest.main()
