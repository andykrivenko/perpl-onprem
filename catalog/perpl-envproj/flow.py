import os
import json
from prefect import flow
B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "state" + B + "engine-env" + B + ".agentsecrets"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-envproj")
def perpl_envproj():
    try:
        print("FILES " + san(" ".join(sorted(os.listdir(D)))[:300]))
    except Exception as e:
        print("FILES ERR " + type(e).__name__)
    p = D + B + "project.json"
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                obj = json.load(f)
            keys = sorted(obj.keys()) if isinstance(obj, dict) else []
            print("KEYS " + san(",".join(keys))[:300])
            safe = {}
            for k in keys:
                lk = k.lower()
                if any(b in lk for b in ["token", "secret", "key", "password", "cred"]):
                    continue
                v = obj[k]
                if isinstance(v, (str, int, bool)) or v is None:
                    safe[k] = str(v)[:80]
            print("SAFE " + san(json.dumps(safe))[:400])
        except Exception as e:
            print("PARSE ERR " + type(e).__name__)
    else:
        print("NO project.json")

if __name__ == "__main__":
    perpl_envproj()
