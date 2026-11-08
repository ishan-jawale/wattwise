"""Live local view of the results report.

    .venv/bin/python clustering/serve.py        # then open http://localhost:8765

Watches clustering/output/ (CSV, run.txt, progress.json) and clustering/report.py.
When one changes, it rebuilds report.html. The open page checks every 2 s and
reloads when the report changes. Run from the project folder.
"""
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OUT = Path("clustering/output")
REPORT = OUT / "report.html"
PORT = 8765
RELOAD = """<script>
let v = null;
setInterval(async () => {
  try {
    const now = await (await fetch("/version", {cache: "no-store"})).text();
    if (v !== null && now !== v) location.reload();
    v = now;
  } catch (e) {}
}, 2000);
</script>"""


def watched():
    files = [Path("clustering/report.py"), *OUT.glob("*.csv"), *OUT.glob("*_run.txt"), OUT / "progress.json"]
    return {str(f): f.stat().st_mtime for f in files if f.exists()}


def rebuild():
    r = subprocess.run([sys.executable, "clustering/report.py"], capture_output=True, text=True)
    print(time.strftime("%H:%M:%S"), "rebuilt" if r.returncode == 0 else "build failed:\n" + r.stderr[-2000:],
          flush=True)


def watch():
    seen = None
    while True:
        now = watched()
        if now != seen:
            time.sleep(0.5)  # let a writer finish the file
            rebuild()
            seen = watched()
        time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/version":
            body = str(REPORT.stat().st_mtime if REPORT.exists() else 0).encode()
            ctype = "text/plain"
        elif self.path in ("/", "/report.html"):
            body = (REPORT.read_text() if REPORT.exists() else "<p>building…</p>").replace("</main>", "</main>" + RELOAD)
            body, ctype = body.encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=watch, daemon=True).start()
    print(f"serving http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
