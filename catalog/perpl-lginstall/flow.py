import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from prefect import flow

SRC = "C:/Perpl_onprem/tools/mcp-limit.js"
NODE = "C:/Perpl_onprem/releases/node/node-v22.24.0-win-x64/node.exe"
NSSM = "C:/Perpl_onprem/releases/nssm/nssm.exe"
OPS = "C:/Perpl_onprem/state/ops"
SVCERR = "C:/Perpl_onprem/logs/nssm-limit.err.log"
JOURNAL = "C:/Perpl_onprem/state/limitguard.jsonl"

PATCHES = [
([
"      if (mode === 'enforce') {",
"        res.writeHead(413, { 'Content-Type': 'application/json' });",
"        res.end(JSON.stringify({ error: 'too_large', limit: 'call_bytes', limit_value: L.limits.call_bytes }));",
"        req.destroy();",
"        done();",
"      }",
], [
"      if (mode === 'enforce') {",
"        res.writeHead(413, { 'Content-Type': 'application/json', 'Connection': 'close' });",
"        res.end(JSON.stringify({ error: 'too_large', limit: 'call_bytes', limit_value: L.limits.call_bytes }));",
"        done();",
"        try { req.unpipe(); } catch (eU) {}",
"        try { if (preq) { preq.destroy(); } } catch (eP) {}",
"        try { req.resume(); } catch (eR) {}",
"      }",
]),
([
"    if (!res.headersSent) { res.writeHead(502, { 'Content-Type': 'application/json' }); }",
"    try { res.end(JSON.stringify({ error: 'upstream_unavailable' })); } catch (e2) {}",
], [
"    try { if (!res.writableEnded) { if (!res.headersSent) { res.writeHead(502, { 'Content-Type': 'application/json' }); } res.end(JSON.stringify({ error: 'upstream_unavailable' })); } } catch (e2) {}",
]),
([
"    res.writeHead(pres.statusCode, pres.headers);",
"    pres.pipe(res);",
], [
"    if (res.headersSent || res.writableEnded) { pres.resume(); return; }",
"    res.writeHead(pres.statusCode, pres.headers);",
"    pres.pipe(res);",
]),
]

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def call(path, method="GET", data=None, headers=None, port=8099):
    req = urllib.request.Request("http://127.0.0.1:" + str(port) + path, data=data, method=method, headers=headers or {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(140).decode("utf-8", "replace"), int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(140).decode("utf-8", "replace"), int((time.time() - t0) * 1000)
    except Exception as e:
        return -1, str(e)[:110], int((time.time() - t0) * 1000)

@flow
def perpl_lginstall():
    before = sha(SRC)
    ts = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    bak = OPS + "/mcp-limit.js.bak-" + ts
    shutil.copy2(SRC, bak)
    print("SHA_BEFORE " + before[:16] + " backup_equal=" + str(sha(bak) == before))
    print("BACKUP " + bak)
    with open(SRC, "r", encoding="utf-8") as f:
        text = f.read()
    for idx, (old, new) in enumerate(PATCHES, 1):
        pat = (chr(13) + "?" + chr(10)).join([re.escape(x) for x in old])
        hits = len(re.findall(pat, text))
        print("MATCH" + str(idx) + " hits=" + str(hits))
        if hits != 1:
            print("ABORT patch " + str(idx))
            return
        text = re.sub(pat, lambda m, n=new: chr(10).join(n), text, count=1)
    with open(SRC, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print("SHA_AFTER " + sha(SRC)[:16])
    pr = subprocess.run([NODE, "--check", SRC], capture_output=True, text=True, timeout=60)
    print("SYNTAX rc=" + str(pr.returncode) + " out=" + json.dumps(((pr.stdout or "") + (pr.stderr or ""))[:200]))
    if pr.returncode != 0:
        shutil.copy2(bak, SRC)
        subprocess.run([NSSM, "restart", "perpl-limit"], capture_output=True, timeout=120)
        print("REVERTED rest=" + str(sha(SRC) == before))
        return
    t0 = time.time()
    subprocess.run([NSSM, "restart", "perpl-limit"], capture_output=True, timeout=120)
    ok = False
    hb = ""
    for i in range(160):
        c, b, ms = call("/__limit/health")
        if c == 200:
            ok = True
            hb = b
            break
        time.sleep(0.25)
    print("RESTART ok=" + str(ok) + " ms=" + str(int((time.time() - t0) * 1000)))
    print("HEALTH " + hb[:260])
    sid = "fixprod-" + str(int(time.time()))
    cyc = 0
    reset = 0
    got413 = 0
    path = "/mcp"
    for i in range(1, 4):
        c1, b1, ms1 = call(path, "POST", b"p" * 2200000, {"mcp-session-id": sid})
        c2, b2, ms2 = call(path, "GET", None, {"mcp-session-id": sid})
        if c1 == 413:
            got413 += 1
        if c2 == -1:
            reset += 1
        print("CYCLE" + str(i) + " path=" + path + " post=" + str(c1) + " ms=" + str(ms1) + " pb=" + b1[:80] + " next=" + str(c2) + " ms=" + str(ms2) + " nb=" + b2[:60])
    print("TOTALS got413=" + str(got413) + " resets=" + str(reset))
    c3, b3, ms3 = call("/probe", "GET", None, {"mcp-session-id": "fresh-" + sid})
    print("FRESH code=" + str(c3) + " ms=" + str(ms3) + " body=" + b3[:80])
    time.sleep(1)
    recs = []
    with open(JOURNAL, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(line)
    shown = 0
    for r in reversed(recs):
        if shown >= 5:
            break
        try:
            o = json.loads(r)
        except Exception:
            continue
        if o.get("decision") in ("call_bytes", "concurrent", "burst", "requests_per_minute", "upstream_error"):
            print("J " + json.dumps(o, ensure_ascii=True)[:340])
            shown += 1
    try:
        sz = os.path.getsize(SVCERR)
        with open(SVCERR, "r", encoding="utf-8", errors="replace") as f:
            tail = f.read()[-500:].strip()
        print("SVCERR size=" + str(sz) + " tail=" + json.dumps(tail))
    except Exception as e:
        print("SVCERR none " + str(e)[:80])

if __name__ == "__main__":
    perpl_lginstall()
