import hashlib
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from prefect import flow

SRC = "C:/Perpl_onprem/tools/mcp-limit.js"
NODE = "C:/Perpl_onprem/releases/node/node-v22.24.0-win-x64/node.exe"
VAR = "C:/Perpl_onprem/state/ops/mcp-limit-var1.js"
ERRF = "C:/Perpl_onprem/state/ops/mcp-limit-var1.stderr.txt"
TEST_PARAMS = "C:/Perpl_onprem/state/params/limitguard-test4.json"
TEST_JOURNAL = "C:/Perpl_onprem/state/limitguard-test4.jsonl"
TEST_STATE = "C:/Perpl_onprem/state/limit-state-test4.json"
UP_PORT = 8096
LI_PORT = 8097

OLD = [
"      if (mode === 'enforce') {",
"        res.writeHead(413, { 'Content-Type': 'application/json' });",
"        res.end(JSON.stringify({ error: 'too_large', limit: 'call_bytes', limit_value: L.limits.call_bytes }));",
"        req.destroy();",
"        done();",
"      }",
]
NEW = [
"      if (mode === 'enforce') {",
"        res.writeHead(413, { 'Content-Type': 'application/json', 'Connection': 'close' });",
"        res.end(JSON.stringify({ error: 'too_large', limit: 'call_bytes', limit_value: L.limits.call_bytes }));",
"        done();",
"        try { req.unpipe(); } catch (eU) {}",
"        try { if (preq) { preq.destroy(); } } catch (eP) {}",
"        try { req.resume(); } catch (eR) {}",
"      }",
]

class Up(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
        except Exception:
            pass
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a):
        pass

def call(url, method="GET", data=None, headers=None):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read(120).decode("utf-8", "replace"), int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(120).decode("utf-8", "replace"), int((time.time() - t0) * 1000)
    except Exception as e:
        return -1, str(e)[:110], int((time.time() - t0) * 1000)

@flow
def perpl_lgvar1():
    with open(SRC, "r", encoding="utf-8") as f:
        text = f.read()
    pat = (chr(13) + "?" + chr(10)).join([re.escape(x) for x in OLD])
    hits = len(re.findall(pat, text))
    print("MATCH hits=" + str(hits))
    if hits != 1:
        print("ABORT")
        return
    new_text = re.sub(pat, lambda m: chr(10).join(NEW), text, count=1)
    with open(VAR, "w", encoding="utf-8", newline="") as f:
        f.write(new_text)
    pr = subprocess.run([NODE, "--check", VAR], capture_output=True, text=True, timeout=60)
    print("SYNTAX rc=" + str(pr.returncode) + " out=" + json.dumps(((pr.stdout or "") + (pr.stderr or ""))[:200]))
    if pr.returncode != 0:
        print("ABORT syntax")
        return
    with open(TEST_PARAMS, "w", encoding="utf-8") as f:
        json.dump({"limitguard": {"requests_per_minute": 500, "burst": 500, "call_bytes": 1024, "concurrent": 8, "mode": "enforce"}}, f)
    if os.path.exists(TEST_JOURNAL):
        os.remove(TEST_JOURNAL)
    up = ThreadingHTTPServer(("127.0.0.1", UP_PORT), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    env = dict(os.environ)
    env["LIMIT_LISTEN"] = str(LI_PORT)
    env["LIMIT_UPSTREAM_HOST"] = "127.0.0.1"
    env["LIMIT_UPSTREAM_PORT"] = str(UP_PORT)
    env["LIMIT_PARAMS"] = TEST_PARAMS
    env["LIMIT_JOURNAL"] = TEST_JOURNAL
    env["LIMIT_MARK"] = "off"
    env["LIMIT_STATE"] = TEST_STATE
    env["LIMIT_MODE"] = ""
    err = open(ERRF, "w", encoding="utf-8")
    proc = subprocess.Popen([NODE, VAR], env=env, cwd="C:/Perpl_onprem", stdout=subprocess.DEVNULL, stderr=err)
    base = "http://127.0.0.1:" + str(LI_PORT)
    ready = False
    for i in range(25):
        c, b2, ms = call(base + "/__limit/health")
        if c == 200:
            ready = True
            break
        time.sleep(0.4)
    print("READY " + str(ready))
    sid = "var1-" + str(int(time.time()))
    ok413 = 0
    resets = 0
    for i in range(1, 4):
        c1, b1, ms1 = call(base + "/big", "POST", b"v" * 2000, {"mcp-session-id": sid})
        c2, b2, ms2 = call(base + "/next", "GET", None, {"mcp-session-id": sid})
        if c1 == 413:
            ok413 += 1
        if c2 == -1:
            resets += 1
        print("CYCLE" + str(i) + " post=" + str(c1) + " ms=" + str(ms1) + " next=" + str(c2) + " ms=" + str(ms2) + " nb=" + b2[:50])
    print("ALIVE " + str(proc.poll() is None))
    print("OK413 " + str(ok413) + " RESETS " + str(resets))
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    err.close()
    up.shutdown()
    with open(ERRF, "r", encoding="utf-8", errors="replace") as f:
        se = f.read().strip()
    print("STDERR " + json.dumps(se[:700]))

if __name__ == "__main__":
    perpl_lgvar1()
