import json
import time
import urllib.error
import urllib.request
from prefect import flow

BASE = "http://127.0.0.1:8099"
JOURNAL = "C:/Perpl_onprem/state/limitguard.jsonl"

def call(path, method="GET", data=None, headers=None):
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read(120).decode("utf-8", "replace"), dict(r.headers), int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(120).decode("utf-8", "replace"), dict(e.headers), int((time.time() - t0) * 1000)
    except Exception as e:
        return -1, str(e)[:120], {}, int((time.time() - t0) * 1000)

@flow
def perpl_lgreset():
    sid = "test-reset-" + str(int(time.time()))
    c, b, h, ms = call("/probe", "POST", b"q" * 2200000, {"mcp-session-id": sid})
    print("BIG code=" + str(c) + " ms=" + str(ms) + " body=" + b[:100])
    for d in [0.5, 0.3, 0.3]:
        time.sleep(d)
        c, b, h, ms = call("/probe", "GET", None, {"mcp-session-id": sid})
        print("NEXT code=" + str(c) + " ms=" + str(ms) + " body=" + b[:100])
    time.sleep(0.5)
    c, b, h, ms = call("/probe", "GET", None, {"mcp-session-id": sid})
    print("LAST code=" + str(c) + " ms=" + str(ms) + " body=" + b[:100])
    recs = []
    with open(JOURNAL, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            recs.append(line)
    print("JOURNAL total=" + str(len(recs)))
    cnt = 0
    for r in reversed(recs):
        try:
            o = json.loads(r)
        except Exception:
            continue
        if o.get("decision") in ("upstream_error", "call_bytes"):
            cnt += 1
            if cnt <= 4:
                print("U " + json.dumps(o, ensure_ascii=True)[:400])
    print("UPSTREAMERR_OR_BYTES " + str(cnt))

if __name__ == "__main__":
    perpl_lgreset()
