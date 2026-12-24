import json
import time
import urllib.error
import urllib.request
from prefect import flow

JOURNAL = "C:/Perpl_onprem/state/limitguard.jsonl"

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
def perpl_lgprod413():
    for path in ["/probe", "/mcp"]:
        sid = "sz413-" + str(int(time.time())) + path.replace("/", "")
        got = 0
        resets = 0
        for i in range(1, 4):
            c1, b1, ms1 = call(path, "POST", b"m" * 2100000, {"mcp-session-id": sid})
            c2, b2, ms2 = call(path, "GET", None, {"mcp-session-id": sid})
            if c1 == 413:
                got += 1
            if c2 == -1:
                resets += 1
            print("C " + path + " n=" + str(i) + " post=" + str(c1) + " ms=" + str(ms1) + " pb=" + b1[:70] + " next=" + str(c2) + " ms=" + str(ms2) + " nb=" + b2[:40])
        print("SUM " + path + " got413=" + str(got) + " resets=" + str(resets))
    time.sleep(1)
    recs = []
    with open(JOURNAL, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(line)
    shown = 0
    for r in reversed(recs):
        if shown >= 4:
            break
        try:
            o = json.loads(r)
        except Exception:
            continue
        if o.get("decision") == "call_bytes":
            print("J " + json.dumps(o, ensure_ascii=True)[:340])
            shown += 1

if __name__ == "__main__":
    perpl_lgprod413()
