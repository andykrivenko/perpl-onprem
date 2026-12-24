import json
import os
import time
import urllib.error
import urllib.request
from prefect import flow

JOURNAL = "C:/Perpl_onprem/state/limitguard.jsonl"
SVCERR = "C:/Perpl_onprem/logs/nssm-limit.err.log"

def call(path, method="GET", data=None, headers=None):
    req = urllib.request.Request("http://127.0.0.1:8099" + path, data=data, method=method, headers=headers or {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(140).decode("utf-8", "replace"), int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(140).decode("utf-8", "replace"), int((time.time() - t0) * 1000)
    except Exception as e:
        return -1, str(e)[:110], int((time.time() - t0) * 1000)

@flow
def perpl_lgpost():
    c, b, ms = call("/__limit/health")
    print("HEALTH " + str(c) + " " + b[:240])
    sid = "post-fix-" + str(int(time.time()))
    codes = {}
    first429 = 0
    ra = ""
    for i in range(1, 36):
        c, b, ms = call("/probe", "GET", None, {"mcp-session-id": sid})
        codes[str(c)] = codes.get(str(c), 0) + 1
        if c == 429 and first429 == 0:
            first429 = i
            ra = b[:100]
    print("RATE codes=" + json.dumps(codes) + " first429=" + str(first429) + " body=" + ra)
    resets = 0
    for i in range(3):
        c, b, ms = call("/probe", "GET", None, {"mcp-session-id": sid + "-after"})
        if c == -1:
            resets += 1
        print("AFTER n=" + str(i + 1) + " code=" + str(c) + " ms=" + str(ms) + " b=" + b[:40])
    print("RESETS_AFTER " + str(resets))
    time.sleep(0.8)
    recs = []
    with open(JOURNAL, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(line)
    shown = 0
    for r in reversed(recs):
        if shown >= 3:
            break
        try:
            o = json.loads(r)
        except Exception:
            continue
        if o.get("result") == "rejected" and o.get("session", "").startswith("post-fix"):
            print("J " + json.dumps(o, ensure_ascii=True)[:400])
            print("KEYS " + json.dumps(sorted(o.keys())))
            shown += 1
    try:
        sz = os.path.getsize(SVCERR)
        with open(SVCERR, "r", encoding="utf-8", errors="replace") as f:
            tail = f.read()[-300:].strip()
        print("SVCERR size=" + str(sz) + " tail=" + json.dumps(tail))
    except Exception as e:
        print("SVCERR none")

if __name__ == "__main__":
    perpl_lgpost()
