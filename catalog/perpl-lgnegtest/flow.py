import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from prefect import flow

TEST_PARAMS = "C:/Perpl_onprem/state/params/limitguard-test.json"
TEST_JOURNAL = "C:/Perpl_onprem/state/limitguard-test.jsonl"
TEST_STATE = "C:/Perpl_onprem/state/limit-state-test.json"
SCRIPT = "C:/Perpl_onprem/tools/mcp-limit.js"
UP_PORT = 8096
LI_PORT = 8097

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

def call(method, url, data=None):
    req = urllib.request.Request(url, data=data, method=method)
    t0 = time.time()
    code = -1
    hdr = {}
    body = b""
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            body = r.read(200)
            code = r.status
            hdr = dict(r.headers)
    except urllib.error.HTTPError as e:
        body = e.read(200)
        code = e.code
        hdr = dict(e.headers)
    except Exception as e:
        body = str(e).encode()
    ms = int((time.time() - t0) * 1000)
    return code, hdr, body, ms

@flow
def perpl_lgnegtest():
    with open(TEST_PARAMS, "w", encoding="utf-8") as f:
        json.dump({"limitguard": {"requests_per_minute": 2, "burst": 30, "call_bytes": 1024, "concurrent": 8, "mode": "enforce"}}, f)
    if os.path.exists(TEST_JOURNAL):
        os.remove(TEST_JOURNAL)
    print("PARAMS written " + TEST_PARAMS)
    node = shutil.which("node")
    if not node:
        for c in ["C:/Program Files/nodejs/node.exe", "C:/Program Files (x86)/nodejs/node.exe", "C:/nodejs/node.exe", "C:/Perpl_onprem/bin/node.exe"]:
            if os.path.exists(c):
                node = c
                break
    print("NODE " + str(node))
    if not node:
        print("FAIL no node")
        return
    up = ThreadingHTTPServer(("127.0.0.1", UP_PORT), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    print("UP started " + str(UP_PORT))
    env = dict(os.environ)
    env["LIMIT_LISTEN"] = str(LI_PORT)
    env["LIMIT_UPSTREAM_HOST"] = "127.0.0.1"
    env["LIMIT_UPSTREAM_PORT"] = str(UP_PORT)
    env["LIMIT_PARAMS"] = TEST_PARAMS
    env["LIMIT_JOURNAL"] = TEST_JOURNAL
    env["LIMIT_MARK"] = "off"
    env["LIMIT_STATE"] = TEST_STATE
    env["LIMIT_MODE"] = ""
    err = open("C:/Perpl_onprem/state/limitguard-test.stderr.txt", "w", encoding="utf-8")
    proc = subprocess.Popen([node, SCRIPT], env=env, cwd="C:/Perpl_onprem", stdout=subprocess.DEVNULL, stderr=err)
    print("PROC pid " + str(proc.pid))
    health = ""
    for i in range(25):
        c, h, b, ms = call("GET", "http://127.0.0.1:" + str(LI_PORT) + "/__limit/health")
        if c == 200:
            health = b.decode("utf-8", "replace")
            break
        time.sleep(0.4)
    print("TESTHEALTH " + health)
    c, h, b, ms = call("GET", "http://127.0.0.1:8099/__limit/health")
    print("PRODHEALTH code=" + str(c) + " " + b.decode("utf-8", "replace"))
    for i in range(1, 4):
        c, h, b, ms = call("GET", "http://127.0.0.1:" + str(LI_PORT) + "/probe" + str(i))
        print("GET" + str(i) + " code=" + str(c) + " ms=" + str(ms) + " retry_after=" + str(h.get("Retry-After")) + " body=" + b.decode("utf-8", "replace"))
    payload = b"x" * 2000
    c, h, b, ms = call("POST", "http://127.0.0.1:" + str(LI_PORT) + "/big", data=payload)
    print("POST2000 code=" + str(c) + " ms=" + str(ms) + " body=" + b.decode("utf-8", "replace"))
    print("ALIVE " + str(proc.poll() is None))
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    err.close()
    print("KILLED rc=" + str(proc.poll()))
    up.shutdown()
    time.sleep(0.3)
    recs = []
    if os.path.exists(TEST_JOURNAL):
        with open(TEST_JOURNAL, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    recs.append(line)
    print("JOURNAL records=" + str(len(recs)))
    for r in recs:
        print("J " + r)
    with open("C:/Perpl_onprem/state/limitguard-test.stderr.txt", "r", encoding="utf-8", errors="replace") as f:
        se = f.read().strip()
    print("STDERR " + json.dumps(se[:600]))

if __name__ == "__main__":
    perpl_lgnegtest()
