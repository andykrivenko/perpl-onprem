import json
import time
import urllib.error
import urllib.request
from prefect import flow

BASE = "http://127.0.0.1:8099"
JOURNAL = "C:/Perpl_onprem/state/limitguard.jsonl"
MARK = "C:/Perpl_onprem/state/limitguard-mark.jsonl"

def call(path, method="GET", data=None, headers=None):
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers or {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read(200).decode("utf-8", "replace"), dict(r.headers), int((time.time() - t0) * 1000)
    except urllib.error.HTTPError as e:
        return e.code, e.read(200).decode("utf-8", "replace"), dict(e.headers), int((time.time() - t0) * 1000)
    except Exception as e:
        return -1, str(e)[:150], {}, int((time.time() - t0) * 1000)

@flow
def perpl_lgprodlive():
    sid = "test-limit-" + str(int(time.time()))
    print("SID " + sid)
    c, b, h, ms = call("/probe", "POST", b"z" * 2100000, {"mcp-session-id": sid})
    print("P413 code=" + str(c) + " ms=" + str(ms) + " body=" + b[:120])
    c2, b2, h2, ms2 = call("/probe", "GET", None, {"mcp-session-id": sid})
    print("AFTER413 code=" + str(c2) + " ms=" + str(ms2) + " body=" + b2[:120])
    sid2 = sid + "-rate"
    codes = {}
    first429 = 0
    ra = ""
    rb = ""
    for i in range(1, 66):
        c, b, h, ms = call("/probe", "GET", None, {"mcp-session-id": sid2})
        codes[str(c)] = codes.get(str(c), 0) + 1
        if c == 429 and first429 == 0:
            first429 = i
            ra = str(h.get("Retry-After"))
            rb = b[:150]
    print("RATE codes=" + json.dumps(codes) + " first429=" + str(first429) + " retry_after=" + ra + " body=" + rb)
    time.sleep(1.2)
    recs = []
    with open(JOURNAL, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(line)
    print("JOURNAL total=" + str(len(recs)))
    shown = 0
    for r in reversed(recs):
        if shown >= 6:
            break
        try:
            o = json.loads(r)
        except Exception:
            continue
        print("J " + json.dumps(o, ensure_ascii=True)[:600])
        print("KEYS " + json.dumps(sorted(o.keys()), ensure_ascii=True))
        shown += 1
    marks = []
    with open(MARK, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                marks.append(line)
    print("MARK total=" + str(len(marks)))
    for r in marks[-3:]:
        print("M " + r[:400])

if __name__ == "__main__":
    perpl_lgprodlive()
