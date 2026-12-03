"""E3: how long the page takes to redraw after a selection, in headless Chrome.

    python build_site.py && python multiverse/browser_latency.py

Serves site/ on localhost, opens a copy of the page with a timing script, and records:
  run      selecting each of the 72 runs (redraws section 5, the calendar and the links into
           sections 1 and 2)
  routine  switching the spec-curve routine (5 routines)
  load     time to download each data file the page reads
Times are real (no virtual time), on this machine. Output: multiverse/output/browser_latency.csv
"""
import json
import subprocess
import threading
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pandas as pd
import websocket  # websocket-client


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
BENCH = """<script>
const wait = setInterval(() => {
  if (!multi.runs.length || !cal.days.length) return;
  clearInterval(wait);
  const out = [];
  multi.runs.forEach(r => { const t = performance.now(); multi.run = r.run_id; drawMultiverse(); out.push(["run", performance.now() - t]); });
  Object.keys(MULTI_IDS).forEach(name => { const t = performance.now(); multi.routine = name; drawMultiverse(); out.push(["routine", performance.now() - t]); });
  performance.getEntriesByType("resource").filter(e => e.name.includes("/data/"))
    .forEach(e => out.push(["load " + e.name.split("/").pop(), e.duration]));
  const pre = document.createElement("pre"); pre.id = "bench"; pre.textContent = JSON.stringify(out); document.body.append(pre);
}, 500);
</script></body>"""

page = Path("site/index.html").read_text()
Path("site/_bench.html").write_text(page.replace("</body>", BENCH))
server = ThreadingHTTPServer(("127.0.0.1", 8766), partial(Quiet, directory="site"))
threading.Thread(target=server.serve_forever, daemon=True).start()
# Chrome DevTools protocol: open the page, then poll until the timing script has written its result
chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", "--remote-debugging-port=9333",
                           "--user-data-dir=/tmp/wattwise-bench-chrome", "http://127.0.0.1:8766/_bench.html"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        time.sleep(1)
        try:
            pages = json.load(urllib.request.urlopen("http://127.0.0.1:9333/json/list"))
            target = [p for p in pages if p["url"].endswith("_bench.html")][0]
            break
        except Exception:
            continue
    ws = websocket.create_connection(target["webSocketDebuggerUrl"])
    result = None
    for i in range(60):
        time.sleep(1)
        ws.send(json.dumps({"id": i, "method": "Runtime.evaluate",
                            "params": {"expression": "document.getElementById('bench')?.textContent || ''"}}))
        result = json.loads(ws.recv())["result"]["result"].get("value")
        if result:
            break
    ws.close()
finally:
    chrome.terminate()
    server.shutdown()
    Path("site/_bench.html").unlink()

rows = json.loads(result)
out = pd.DataFrame(rows, columns=["action", "ms"])
out.round(1).to_csv("multiverse/output/browser_latency.csv", index=False)
print(out.groupby("action")["ms"].describe()[["count", "50%", "max"]].round(1).to_string())
