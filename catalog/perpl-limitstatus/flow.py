import json, os, socket, subprocess, urllib.request

BASE = r"C:\Perpl_onprem"
LCH = os.path.join(BASE, "bin", "start-mcp-bridge.cmd")

def say(t):
    print(str(t).encode("ascii", "replace").decode("ascii")[:1500])

def tcp(port):
    s = socket.socket(); s.settimeout(2)
    try:
        s.connect(("127.0.0.1", port)); return True
    except Exception:
        return False
    finally:
        try: s.close()
        except Exception: pass

PS = ("Get-Service perpl-bridge,perpl-limit -ErrorAction SilentlyContinue | ForEach-Object { 'SVC|'+$_.Name+'|'+$_.Status+'|'+$_.StartType }; "
      "(Get-ScheduledTask -TaskName 'perpl-limit-migrate' -ErrorAction SilentlyContinue | ForEach-Object { 'TASK|'+$_.TaskName+'|'+$_.State })")
p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], capture_output=True, text=True, timeout=120)
say(((p.stdout or "") + (p.stderr or "")).strip()[:600])

res = {"port8099": tcp(8099), "port8100": tcp(8100)}
try:
    with open(LCH, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    res["launcher_8099"] = "--port=8099" in txt
    res["launcher_8100"] = "--port=8100" in txt
except Exception as e:
    res["launcher_error"] = str(e)[:100]
try:
    with urllib.request.urlopen("http://127.0.0.1:8099/__limit/health", timeout=10) as r:
        res["health"] = r.read(400).decode("utf-8", "replace")
except Exception as e:
    res["health"] = "ERR " + str(e)[:120]
for f in ["limit-migrate-report.json", "limit-migrate.log"]:
    path = os.path.join(BASE, "state", f)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            data = fh.read()
        res[f] = data[:1800]
say(json.dumps(res, ensure_ascii=True)[:4000])
print("RC 0")
