"""Quartz Calibrator's window.

The window is a small web page served from this computer only (127.0.0.1, behind a random key,
so no website can reach it). It opens in its own app window where the system has a web view
(Windows, Mac), and in the web browser anywhere else (a Steam Deck, most Linux).
"""

from __future__ import annotations

import json
import mimetypes
import os
import platform
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import bookinfo, models
from .calibrate import Cancelled, calibrate

UI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
VERSION = "0.1.0"


class Job:
    """One calibration at a time, and what the window shows about it."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.state = "idle"  # idle, model, running, done, error, cancelled
        self.stage = ""
        self.fraction = 0.0
        self.detail = ""
        self.started = 0.0
        self.result: dict | None = None
        self.error = ""
        self.device = ""
        self.cancel = False

    def snapshot(self) -> dict:
        with self.lock:
            left = None
            if self.state == "running" and self.fraction > 0.03:
                spent = time.time() - self.started
                left = spent / self.fraction * (1 - self.fraction)
            return {
                "state": self.state, "stage": self.stage, "fraction": self.fraction, "detail": self.detail,
                "seconds_left": left, "result": self.result, "error": self.error, "device": self.device,
            }


class App:
    def __init__(self) -> None:
        self.ebook: dict | None = None
        self.audio: dict | None = None
        self.out: str | None = None
        self.job = Job()
        self.window = None  # the app window, when there is one
        self.gpu = _has_gpu()

    # ---- What the page can ask for ----------------------------------------------------------

    def state(self) -> dict:
        return {
            "ebook": self.ebook, "audio": self.audio, "out": self.out or self._default_out(),
            "job": self.job.snapshot(), "gpu": self.gpu, "version": VERSION,
            "can_drop": self.window is not None, "system": platform.system(),
        }

    def _default_out(self) -> str | None:
        if not self.ebook:
            return None
        return os.path.splitext(self.ebook["path"])[0] + ".readalong.json"

    def choose(self, what: str) -> dict:
        if self.job.state in ("running", "model"):
            return self.state()
        if what == "ebook":
            path = self._dialog("open", "Choose the ebook", [("EPUB books", "*.epub")])
            if path:
                self.use(path)
        elif what == "audio_folder":
            path = self._dialog("folder", "Choose the audiobook's folder")
            if path:
                self.use(path, audio=True)
        elif what == "audio_file":
            path = self._dialog("open", "Choose the audiobook", [("Audiobooks", "*.m4b *.m4a *.mp3 *.aac *.ogg *.opus *.flac *.wav *.wma *.mka")])
            if path:
                self.use(path, audio=True)
        elif what == "out" and self.ebook:
            path = self._dialog("save", "Save the Read-Along map as", [("Read-Along maps", "*.readalong.json")], self._default_out())
            if path:
                self.out = path if path.endswith(".json") else path + ".readalong.json"
        return self.state()

    def use(self, path: str, audio: bool | None = None) -> dict:
        """A dropped or chosen file: an EPUB is the ebook, anything else the audiobook."""
        path = os.path.abspath(path)
        if audio is None:
            audio = not path.lower().endswith(".epub")
        if self.job.state in ("done", "error", "cancelled"):
            self.job.reset()
        if audio:
            self.audio = bookinfo.audiobook(path)
        else:
            self.ebook = bookinfo.ebook(path)
            self.out = None
        return self.state()

    def start(self) -> dict:
        if not (self.ebook and self.audio) or self.job.state in ("running", "model"):
            return self.state()
        self.job.reset()
        self.job.state = "model"
        threading.Thread(target=self._run, daemon=True).start()
        return self.state()

    def cancel(self) -> dict:
        self.job.cancel = True
        return self.state()

    def again(self) -> dict:
        self.job.reset()
        self.ebook = self.audio = self.out = None
        return self.state()

    def reveal(self) -> dict:
        result = self.job.result
        if result:
            _reveal(result["path"])
        return self.state()

    # ---- The work ---------------------------------------------------------------------------

    def _run(self) -> None:
        job = self.job
        try:
            name = models.needed(self.gpu)
            if not models.have(name):
                with job.lock:
                    job.detail = "Getting the speech model, just this once"

                def got(f: float) -> None:
                    with job.lock:
                        job.fraction = f
                    if job.cancel:
                        raise Cancelled()

                models.fetch(name, got)
            with job.lock:
                job.state, job.fraction, job.started = "running", 0.0, time.time()

            def step(stage: str, fraction: float, detail: str) -> None:
                with job.lock:
                    job.stage, job.fraction, job.detail = stage, fraction, detail

            def say(line: str) -> None:
                if line.startswith("Listening on: "):
                    with job.lock:
                        job.device = line.split(": ", 1)[1]

            result = calibrate(
                self.ebook["path"], self.audio["path"], models.MODEL_DIR, self.out,
                prefer_gpu=self.gpu, say=say, step=step, cancelled=lambda: job.cancel,
            )
            with job.lock:
                job.state = "done"
                job.fraction = 1.0
                job.result = {
                    "path": result.path, "file": os.path.basename(result.path), "timed": result.timed,
                    "sentences": result.sentences, "heard": round(min(result.narration_matched, 1) * 100),
                    "seconds": round(result.seconds), "audio_seconds": round(result.audio_seconds), "device": result.device,
                }
        except Cancelled:
            with job.lock:
                job.state = "cancelled"
        except Exception as e:  # shown in the window rather than lost
            with job.lock:
                job.state, job.error = "error", str(e) or e.__class__.__name__

    # ---- Choosing files ---------------------------------------------------------------------

    def _dialog(self, kind: str, title: str, types=None, start: str | None = None) -> str | None:
        if self.window is not None:
            import webview

            mode = {"open": webview.OPEN_DIALOG, "folder": webview.FOLDER_DIALOG, "save": webview.SAVE_DIALOG}[kind]
            file_types = tuple(f"{label} ({pattern})" for label, pattern in (types or []))
            kwargs = {"file_types": file_types} if file_types and kind != "folder" else {}
            if kind == "save" and start:
                kwargs["directory"] = os.path.dirname(start)
                kwargs["save_filename"] = os.path.basename(start)
            picked = self.window.create_file_dialog(mode, **kwargs)
            if not picked:
                return None
            return picked if isinstance(picked, str) else picked[0]
        return _tk_dialog(kind, title, types or [], start)


def _has_window_support() -> bool:
    """Windows and Macs have a web view built in; Linux needs GTK or Qt, which often isn't there."""
    if platform.system() != "Linux":
        return True
    import importlib.util

    return any(importlib.util.find_spec(m) for m in ("gi", "qtpy"))


def _has_gpu() -> bool:
    try:
        import onnxruntime as ort

        return any(p in ort.get_available_providers() for p in ("CUDAExecutionProvider", "DmlExecutionProvider", "CoreMLExecutionProvider"))
    except Exception:
        return False


def _tk_dialog(kind: str, title: str, types, start) -> str | None:
    """A file dialog in its own process, for when there's no app window to own one."""
    script = (
        "import sys,json,tkinter as tk\nfrom tkinter import filedialog as d\n"
        "r=tk.Tk();r.withdraw();r.attributes('-topmost',True)\n"
        "k,t,ty,s=json.loads(sys.argv[1])\n"
        "ty=[tuple(x) for x in ty]+[('All files','*')]\n"
        "p=d.askdirectory(title=t) if k=='folder' else d.asksaveasfilename(title=t,filetypes=ty,initialfile=s or '') if k=='save' else d.askopenfilename(title=t,filetypes=ty)\n"
        "print(p or '')\n"
    )
    try:
        out = subprocess.run([sys.executable, "-c", script, json.dumps([kind, title, types, start and os.path.basename(start)])],
                             capture_output=True, text=True, timeout=600)
        return out.stdout.strip() or None
    except Exception:
        return None


def _reveal(path: str) -> None:
    system = platform.system()
    if system == "Windows":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif system == "Darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


# ---- The little web server ----------------------------------------------------------------------


def serve(app: App, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    key = secrets.token_urlsafe(16)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:  # quiet
            pass

        def _send(self, body: bytes, kind: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?")[0]
            if path in ("/", f"/{key}", f"/{key}/"):
                html = open(os.path.join(UI, "index.html"), encoding="utf-8").read().replace("{{KEY}}", key)
                return self._send(html.encode(), "text/html; charset=utf-8")
            file = os.path.normpath(os.path.join(UI, path.lstrip("/")))
            if not file.startswith(UI + os.sep) or not os.path.isfile(file):
                return self._send(b"", "text/plain", 404)
            kind = mimetypes.guess_type(file)[0] or "application/octet-stream"
            return self._send(open(file, "rb").read(), kind)

        def do_POST(self) -> None:
            # Only the page this server handed out knows the key.
            if self.headers.get("X-Calibrator-Key") != key:
                return self._send(b"{}", "application/json", 403)
            name = self.path.strip("/").split("/")[-1]
            length = int(self.headers.get("Content-Length") or 0)
            args = json.loads(self.rfile.read(length) or b"{}") if length else {}
            actions = {
                "state": lambda: app.state(),
                "choose": lambda: app.choose(args.get("what", "")),
                "use": lambda: app.use(args["path"], args.get("audio")),
                "start": app.start, "cancel": app.cancel, "again": app.again, "reveal": app.reveal,
            }
            if name not in actions:
                return self._send(b"{}", "application/json", 404)
            try:
                body = actions[name]()
            except Exception as e:
                body = {**app.state(), "problem": str(e)}
            return self._send(json.dumps(body).encode(), "application/json")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/{key}"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    app = App()
    server, url = serve(app)
    if "--browser" not in argv and _has_window_support():
        try:
            import webview

            window = webview.create_window(
                "Quartz Calibrator", url, width=1080, height=760, min_size=(860, 640), background_color="#1e1a2e",
            )
            app.window = window

            def dropped(event) -> None:
                for f in (event.get("dataTransfer") or {}).get("files") or []:
                    full = f.get("pywebviewFullPath")
                    if full:
                        app.use(full)

            def ready() -> None:
                try:
                    from webview.dom import DOMEventHandler

                    window.dom.document.events.drop += DOMEventHandler(dropped, True, True)
                except Exception:
                    pass

            webview.start(ready)
            return 0
        except Exception as e:
            print(f"No app window here ({e.__class__.__name__}); opening in the web browser instead.")
            app.window = None
    print(f"Quartz Calibrator is open at {url}")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
