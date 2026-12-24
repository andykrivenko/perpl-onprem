import os
import socket
import subprocess
import time
import urllib.request

ST = r"C:\Perpl_onprem\state"
NSSM = r"C:\Perpl_onprem\tools\nssm.exe"


def run(cmd):
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        out = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
        return p.returncode, out.strip()
    except Exception as e:
        return -1, "ERR " + str(e)


print("NOW|" + time.strftime("%Y-%m-%dT%H:%M:%S"))
lp = os.path.join(ST, "limit-migrate.log")
if os.path.exists(lp):
    with open(lp, "rb") as f:
        txt = f.read().decode("utf-8", "replace")
    marks = ["task removed", "SUCCESS", "health", "DONE", "RESULT", "ROLLBACK"]
    for line in txt.replace("\r\n", "\n").split("\n"):
        if any(m.lower() in line.lower() for m in marks):
            print("LOGL|" + line.strip()[:200])
    print("LOGSIZE|" + str(len(txt)))
else:
    print("LOGL|ABSENT")
for name in ["perpl-rollback-timer", "perpl-limit-migrate"]:
    rc, out = run(["schtasks", "/query", "/tn", name])
    print("TASK|" + name + " rc=" + str(rc) + " len=" + str(len(out)))
for svc in ["perpl-bridge", "perpl-limit"]:
    print("SVC|" + svc + "=" + run([NSSM, "status", svc])[1][:40])
for port in (8099, 8100):
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect(("127.0.0.1", port))
        print("PORT|" + str(port) + "=open")
    except Exception:
        print("PORT|" + str(port) + "=closed")
    finally:
        s.close()
try:
    r = urllib.request.urlopen("http://127.0.0.1:8099/__limit/health", timeout=5)
    print("HEALTH|" + str(r.status) + " " + r.read().decode("utf-8", "replace")[:300])
except Exception as e:
    print("HEALTH|err " + str(e)[:140])
for name in ["migrate-ok.json", "migrate-abort.json"]:
    p = os.path.join(ST, name)
    if os.path.exists(p):
        with open(p, "rb") as f:
            print("F|" + name + " " + " ".join(f.read().decode("utf-8-sig", "replace").split())[:160])
    else:
        print("F|" + name + " ABSENT")
print("RC 0")

