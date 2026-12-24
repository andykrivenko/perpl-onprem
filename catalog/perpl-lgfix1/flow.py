import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from prefect import flow

SRC = "C:/Perpl_onprem/tools/mcp-limit.js"
NODE = "C:/Perpl_onprem/releases/node/node-v22.24.0-win-x64/node.exe"
NSSM = "C:/Perpl_onprem/releases/nssm/nssm.exe"
OPS = "C:/Perpl_onprem/state/ops"
TEST_PARAMS = "C:/Perpl_onprem/state/params/limitguard-test3.json"
TEST_JOURNAL = "C:/Perpl_onprem/state/limitguard-test3.jsonl"
TEST_STATE = "C:/Perpl_onprem/state/limit-state-test3.json"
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
"        res.on('finish', function () { try { req.resume(); } catch (eR) {} });",
"        function closeSock() { try { if (res.socket) { res.socket.end(); } } catch (eS) {} }",
"        req.on('end', closeSock);",
"        req.on('close', closeSock);",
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

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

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

def restart():
    t0 = time.time()
    pr = subprocess.run([NSSM, "restart", "perpl-limit"], capture_output=True, timeout=120)
    ok = False
    for i in range(160):
        c, b, ms = call("http://127.0.0.1:8099/__limit/health")
        if c == 200:
            ok = True
            break
        time.sleep(0.25)
    return ok, int((time.time() - t0) * 1000), b if ok else ""

@flow
def perpl_lgfix1():
    if not os.path.exists(OPS):
        os.makedirs(OPS)
    before = sha(SRC)
    ts = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    bak = OPS + "/mcp-limit.js.bak-" + ts
    shutil.copy2(SRC, bak)
    print("SHA_BEFORE " + before[:16])
    print("BACKUP " + bak)
    print("SHA_BACKUP " + sha(bak)[:16] + " equal=" + str(sha(bak) == before))
    shutil.copy2(bak, SRC)
    print("ROLLBACK_COPY equal=" + str(sha(SRC) == before))
    ok, ms, b = restart()
    print("ROLLBACK_RESTART ok=" + str(ok) + " ms=" + str(ms) + " health=" + b[:160])
    with open(SRC, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    crlf = chr(13) + chr(10) in text
    nl = chr(13) + chr(10) if crlf else chr(10)
    pat = (chr(13) + chr(10) + "?").join([re.escape(x) for x in OLD])
    hits = len(re.findall(pat, text))
    print("MATCH hits=" + str(hits) + " crlf=" + str(crlf))
    if hits != 1:
        print("ABORT no unique match")
        return
    new_text = re.sub(pat, nl.join(NEW).replace("\\", "\\\\"), text, count=1)
    with open(SRC, "wb") as f:
        f.write(new_text.encode("utf-8"))
    print("SHA_AFTER " + sha(SRC)[:16])
    with open(SRC, "r", encoding="utf-8", errors="replace") as f:
        back = f.read()
    print("READBACK unpipe=" + str(back.count("req.unpipe")) + " destroy=" + str(back.count("req.destroy(")) + " connclose=" + str(back.count("'Connection': 'close'")))
    pr = subprocess.run([NODE, "--check", SRC], capture_output=True, text=True, timeout=60)
    print("SYNTAX rc=" + str(pr.returncode) + " out=" + json.dumps(((pr.stdout or "") + (pr.stderr or "")).replace(chr(10), " ")[:400]))
    if pr.returncode != 0:
        shutil.copy2(bak, SRC)
        print("REVERTED_ON_SYNTAX")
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
    proc = subprocess.Popen([NODE, SRC], env=env, cwd="C:/Perpl_onprem", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = "http://127.0.0.1:" + str(LI_PORT)
    ready = False
    for i in range(25):
        c, b2, ms = call(base + "/__limit/health")
        if c == 200:
            ready = True
            break
        time.sleep(0.4)
    print("TEST_READY " + str(ready))
    sid = "fix-test-" + str(int(time.time()))
    resets = 0
    for i in range(1, 4):
        c1, b1, ms1 = call(base + "/big", "POST", b"w" * 2000, {"mcp-session-id": sid})
        c2, b2, ms2 = call(base + "/next", "GET", None, {"mcp-session-id": sid})
        if c2 == -1:
            resets += 1
        print("CYCLE" + str(i) + " post=" + str(c1) + " ms=" + str(ms1) + " body=" + b1[:60] + " next=" + str(c2) + " ms=" + str(ms2) + " nbody=" + b2[:60])
    print("RESETS " + str(resets))
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    up.shutdown()
    time.sleep(0.3)
    if os.path.exists(TEST_JOURNAL):
        with open(TEST_JOURNAL, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    print("J " + line[:300])

if __name__ == "__main__":
    perpl_lgfix1()
