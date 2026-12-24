import hashlib
import json
import os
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
BAK = "C:/Perpl_onprem/state/ops/mcp-limit.js.bak-20261224-122006"

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def call(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read(300).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(200).decode("utf-8", "replace")
    except Exception as e:
        return -1, str(e)[:120]

@flow
def perpl_lgrevert():
    print("SHA_BAK " + sha(BAK)[:16])
    shutil.copy2(BAK, SRC)
    print("SHA_NOW " + sha(SRC)[:16] + " matches_bak=" + str(sha(SRC) == sha(BAK)))
    with open(SRC, "r", encoding="utf-8", errors="replace") as f:
        back = f.read()
    print("CHECK unpipe=" + str(back.count("req.unpipe")) + " connclose=" + str(back.count("'Connection': 'close'")) + " reqdestroy=" + str(back.count("req.destroy(")))
    pr = subprocess.run([NODE, "--check", SRC], capture_output=True, text=True, timeout=60)
    print("SYNTAX rc=" + str(pr.returncode))
    t0 = time.time()
    subprocess.run([NSSM, "restart", "perpl-limit"], capture_output=True, timeout=120)
    ok = False
    b = ""
    for i in range(160):
        c, b2 = call("http://127.0.0.1:8099/__limit/health")
        if c == 200:
            ok = True
            b = b2
            break
        time.sleep(0.25)
    print("RESTART ok=" + str(ok) + " ms=" + str(int((time.time() - t0) * 1000)))
    print("HEALTH " + b[:300])

if __name__ == "__main__":
    perpl_lgrevert()
