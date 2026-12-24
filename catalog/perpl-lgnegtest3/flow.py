import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from prefect import flow

TEST_PARAMS = "C:/Perpl_onprem/state/params/limitguard-test2.json"
TEST_JOURNAL = "C:/Perpl_onprem/state/limitguard-test2.jsonl"
TEST_STATE = "C:/Perpl_onprem/state/limit-state-test2.json"
SCRIPT = "C:/Perpl_onprem/tools/mcp-limit.js"
NODE = "C:/Perpl_onprem/releases/node/node-v22.24.0-win-x64/node.exe"
UP_PORT = 8096
LI_PORT = 8098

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
    return code, hdr, body, int((time.time() - t0) * 1000)

@flow
def perpl_lgnegtest3():
    p = "SYSTEM\\\\CurrentControlSet\\\\Services\\\\perpl-limit\\\\Parameters"
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, p)
        i = 0
        while True:
            try:
                n, v, t = winreg.EnumValue(k, i)
                i += 1
                print("ENV " + str(n) + "=" + json.dumps(str(v)[:300]))
            except OSError:
                break
        winreg.CloseKey(k)
    except Exception as e:
        print("ENVERR " + json.dumps(str(e)[:120]))
    with open(TEST_PARAMS, "w", encoding="utf-8") as f:
        json.dump({"limitguard": {"requests_per_minute": 100, "burst": 100, "call_bytes": 1024, "concurrent": 8, "mode": "enforce"}}, f)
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
    proc = subprocess.Popen([NODE, SCRIPT], env=env, cwd="C:/Perpl_onprem", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("PROC pid " + str(proc.pid))
    for i in range(25):
        c, h, b, ms = call("GET", "http://127.0.0.1:" + str(LI_PORT) + "/__limit/health")
        if c == 200:
            print("TESTHEALTH " + b.decode("utf-8", "replace"))
            break
        time.sleep(0.4)
    c, h, b, ms = call("GET", "http://127.0.0.1:" + str(LI_PORT) + "/small")
    print("GETSMALL code=" + str(c) + " ms=" + str(ms) + " body=" + b.decode("utf-8", "replace"))
    payload = b"x" * 2000
    c, h, b, ms = call("POST", "http://127.0.0.1:" + str(LI_PORT) + "/big", data=payload)
    print("POST2000 code=" + str(c) + " ms=" + str(ms) + " body=" + b.decode("utf-8", "replace"))
    c, h, b, ms = call("POST", "http://127.0.0.1:" + str(LI_PORT) + "/small2", data=b"y" * 500)
    print("POST500 code=" + str(c) + " ms=" + str(ms) + " body=" + b.decode("utf-8", "replace"))
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()
    print("KILLED rc=" + str(proc.poll()))
    up.shutdown()
    time.sleep(0.3)
    if os.path.exists(TEST_JOURNAL):
        with open(TEST_JOURNAL, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    print("J " + line)

if __name__ == "__main__":
    perpl_lgnegtest3()
