#!/usr/bin/env python3
"""Loopback-only Markdown editor and Jekyll preview. No Git operations."""
import argparse
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".preview/site"
STATE = {"version": 0, "building": False, "error": ""}
LOCK = threading.Lock()
TOKEN = secrets.token_urlsafe(32)
WRITE_LOCK = threading.Lock()


def editable():
    paths = [ROOT / "index.md", ROOT / "work/introduction.md", ROOT / "cv.md"]
    paths += sorted((ROOT / "_projects").glob("*.md"))
    paths += sorted((ROOT / "_posts").glob("*.md"))
    return {str(p.relative_to(ROOT)): p for p in paths
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(ROOT.resolve())}


def revision(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot():
    paths = [ROOT / "_config.yml", ROOT / "index.md", ROOT / "cv.md", ROOT / "work/index.html",
             ROOT / "work/introduction.md", ROOT / "projects/index.html", ROOT / "blog/index.html"]
    for folder in ("_layouts", "_includes", "_data", "_projects", "_posts", "css", "assets"):
        paths += list((ROOT / folder).rglob("*"))
    return tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(paths) if p.is_file())


def build():
    staging = ROOT / ".preview/staging"
    previous = ROOT / ".preview/previous"
    with LOCK:
        STATE["building"] = True
    try:
        result = subprocess.run(
            ["bundle", "exec", "jekyll", "build", "--destination", str(staging)],
            cwd=ROOT, capture_output=True, text=True, timeout=120)
        with LOCK:
            STATE["error"] = "" if result.returncode == 0 else (result.stdout + result.stderr)[-10000:]
            if result.returncode == 0:
                if previous.exists():
                    shutil.rmtree(previous)
                if BUILD.exists():
                    BUILD.rename(previous)
                staging.rename(BUILD)
                STATE["version"] += 1
    except (OSError, subprocess.TimeoutExpired) as error:
        with LOCK:
            STATE["error"] = str(error)
    finally:
        with LOCK:
            STATE["building"] = False


def watch():
    previous = snapshot()
    while True:
        time.sleep(.5)
        current = snapshot()
        if current != previous:
            # Coalesce typing/save bursts; the next pass catches changes during a build.
            time.sleep(.3)
            previous = snapshot()
            build()


def preview_url(path):
    if path.startswith("_projects/"):
        return "/projects/" + Path(path).stem + "/"
    if path == "cv.md":
        return "/cv"
    if path == "work/introduction.md":
        return "/work/"
    return "/"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BUILD), **kwargs)

    def log_message(self, *_args):
        pass

    def allowed_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",
                                            f"localhost:{self.server.server_port}")

    def send_data(self, status, payload, mime="application/json; charset=utf-8"):
        data = payload if isinstance(payload, bytes) else (payload.encode() if isinstance(payload, str) else json.dumps(payload).encode())
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.allowed_host():
            return self.send_data(403, {"error": "Use localhost or 127.0.0.1"})
        parts = urlsplit(self.path)
        if parts.path in ("/__editor", "/__editor/"):
            html = (ROOT / "scripts/editor.html").read_text().replace("__TOKEN__", TOKEN)
            return self.send_data(200, html, "text/html; charset=utf-8")
        if parts.path == "/__editor/api/files":
            return self.send_data(200, [{"path": p, "url": preview_url(p)} for p in editable()])
        if parts.path == "/__editor/api/status":
            with LOCK:
                state = dict(STATE)
            return self.send_data(200, state)
        if parts.path == "/__editor/api/file":
            name = parse_qs(parts.query).get("path", [""])[0]
            path = editable().get(name)
            if path is None:
                return self.send_data(404, {"error": "File is not editable"})
            return self.send_data(200, {"content": path.read_text(), "revision": revision(path)})
        # Only the compiled site is served. Private source files are never static routes.
        relative = unquote(parts.path).lstrip("/")
        target = (BUILD / relative).resolve()
        if not target.is_relative_to(BUILD.resolve()):
            return self.send_data(404, {"error": "Not found"})
        if any(part.startswith(".") for part in Path(relative).parts):
            return self.send_data(404, {"error": "Not found"})
        if target.is_dir():
            target /= "index.html"
        if not target.exists() and not target.suffix:
            target = target.with_suffix(".html")
        if not target.is_file():
            return self.send_data(404, "Not found", "text/plain")
        if target.suffix == ".html":
            with LOCK:
                current = STATE["version"]
            reload_script = (
                "<script>(()=>{let version=" + str(current)
                + ";setInterval(async()=>{try{const s=await fetch('/__editor/api/status').then(r=>r.json());"
                + "if(s.version>version)location.reload()}catch(_){}},1000)})();</script>")
            return self.send_data(200, target.read_text().replace("</body>", reload_script + "</body>"),
                                  "text/html; charset=utf-8")
        return self.send_data(200, target.read_bytes(), self.guess_type(str(target)))

    def do_POST(self):
        if not self.allowed_host() or self.headers.get("X-Editor-Token") != TOKEN:
            return self.send_data(403, {"error": "Invalid editor session"})
        if urlsplit(self.path).path != "/__editor/api/file":
            return self.send_data(404, {"error": "Not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1_000_000:
                raise ValueError("Invalid file size")
            payload = json.loads(self.rfile.read(length))
            name = payload["path"]
            text = payload["content"]
            if not isinstance(text, str):
                raise ValueError("Content must be text")
            with WRITE_LOCK:
                path = editable().get(name)
                if path is None:
                    return self.send_data(404, {"error": "File is not editable"})
                if payload.get("revision") != revision(path):
                    return self.send_data(409, {"error": "Changed on disk. Your draft is kept; reload the disk version before saving."})
                # Atomic replacement on the same filesystem.
                temporary = path.with_name("." + path.name + ".editor-tmp")
                temporary.write_text(text, encoding="utf-8")
                temporary.replace(path)
                new_revision = revision(path)
            return self.send_data(200, {"revision": new_revision})
        except (KeyError, ValueError, TypeError, OSError) as error:
            return self.send_data(400, {"error": str(error)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4173)
    args = parser.parse_args()
    # Bind before building, so a second launch cannot race the existing builder.
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    build()
    if STATE["error"]:
        print(STATE["error"], flush=True)
        server.server_close()
        raise SystemExit(1)
    threading.Thread(target=watch, daemon=True).start()
    print(f"Editor: http://localhost:{args.port}/__editor/\nPreview: http://localhost:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
