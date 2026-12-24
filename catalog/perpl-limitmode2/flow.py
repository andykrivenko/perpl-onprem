import datetime
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import winreg
from prefect import flow

SVC = "SYSTEM\\\\CurrentControlSet\\\\Services\\\\perpl-limit\\\\Parameters"
EV = "C:/Perpl_onprem/state/ops/perpl-limit-env-before.json"
HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

def health():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8099/__limit/health", timeout=3) as r:
            return r.status, r.read(400).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(200).decode("utf-8", "replace")
    except Exception as e:
        return -1, str(e)[:120]

def find_nssm():
    w = shutil.which("nssm")
    if w:
        return w
    for c in ["C:/Perpl_onprem/bin/nssm.exe", "C:/Perpl_onprem/releases/nssm/nssm.exe", "C:/Perpl_onprem/nssm.exe", "C:/Windows/System32/nssm.exe"]:
        if os.path.exists(c):
            return c
    for root in ["C:/Perpl_onprem/bin", "C:/Perpl_onprem/releases", "C:/Perpl_onprem/tools"]:
        for dirpath, dirnames, filenames in os.walk(root):
            if dirpath.count(os.sep) - root.count(os.sep) > 2:
                continue
            for fn in filenames:
                if fn.lower() == "nssm.exe":
                    return os.path.join(dirpath, fn)
    return None

@flow
def perpl_limitmode2():
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(now + " working" + chr(10) + "auto_prev=" + now + chr(10) + "agent=" + now + " status=working note=task7-env-fix" + chr(10))
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SVC, 0, winreg.KEY_READ)
    before = {}
    i = 0
    while True:
        try:
            n, v, t = winreg.EnumValue(k, i)
            i += 1
            if isinstance(v, list):
                before[n] = [str(x) for x in v]
            else:
                before[n] = str(v)
        except OSError:
            break
    winreg.CloseKey(k)
    env = before.get("AppEnvironmentExtra", [])
    if isinstance(env, str):
        env = [env]
    print("BEFORE " + json.dumps(env))
    with open(EV, "w", encoding="utf-8") as f:
        json.dump({"captured": now, "params": before}, f, ensure_ascii=False, indent=2)
    print("EVIDENCE " + EV)
    keep = [x for x in env if not x.startswith("LIMIT_MODE")]
    dropped = [x for x in env if x.startswith("LIMIT_MODE")]
    print("DROPPED " + json.dumps(dropped))
    print("KEEP " + json.dumps(keep))
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SVC, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
        winreg.SetValueEx(k, "AppEnvironmentExtra", 0, winreg.REG_MULTI_SZ, keep)
        winreg.CloseKey(k)
        print("WRITE ok")
    except Exception as e:
        print("WRITE fail " + json.dumps(str(e)[:160]))
        print("BLOCKED no-admin")
        return
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SVC, 0, winreg.KEY_READ)
    after = winreg.QueryValueEx(k, "AppEnvironmentExtra")[0]
    winreg.CloseKey(k)
    print("AFTER " + json.dumps(after if isinstance(after, list) else [after]))
    nssm = find_nssm()
    print("NSSM " + str(nssm))
    c0, b0 = health()
    print("PREHEALTH code=" + str(c0) + " " + b0[:200])
    t0 = time.time()
    rc = -1
    out = ""
    if nssm:
        pr = subprocess.run([nssm, "restart", "perpl-limit"], capture_output=True, text=True, timeout=120)
        rc = pr.returncode
        out = (pr.stdout or "") + (pr.stderr or "")
    else:
        pr = subprocess.run(["sc.exe", "stop", "perpl-limit"], capture_output=True, text=True, timeout=120)
        out = (pr.stdout or "") + (pr.stderr or "")
        time.sleep(3)
        pr2 = subprocess.run(["sc.exe", "start", "perpl-limit"], capture_output=True, text=True, timeout=120)
        rc = pr2.returncode
        out += (pr2.stdout or "") + (pr2.stderr or "")
    print("RESTART rc=" + str(rc) + " out=" + json.dumps(out.replace(chr(10), " ")[:300]))
    ok = False
    seen = ""
    for i in range(120):
        c, b = health()
        if c == 200:
            ok = True
            seen = b
            break
        time.sleep(0.25)
    dt = int((time.time() - t0) * 1000)
    print("RECOVER ok=" + str(ok) + " ms=" + str(dt))
    print("HEALTH " + seen[:400])

if __name__ == "__main__":
    perpl_limitmode2()
