import subprocess
import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

@flow(name="perpl-ports")
def perpl_ports():
    r = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True)
    out = r.stdout.decode("utf-8", "replace")
    want = ["8099", "8100", "4096", "4040", "4200", "8702"]
    seen = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        if parts[0] != "TCP":
            continue
        local = parts[1]
        port = local.rsplit(":", 1)[-1]
        if port in want and parts[3] == "LISTENING":
            seen.setdefault(port, []).append(parts[4])
    for p in want:
        pids = seen.get(p, [])
        print("PORT " + p + " listeners=" + str(len(pids)) + " pids=" + ",".join(pids[:6]))
    r2 = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Process -Id (" + ",".join(sorted(set([x for v in seen.values() for x in v]))) + ") -ErrorAction SilentlyContinue | ForEach-Object { 'PROC ' + $_.Id + ' | ' + $_.ProcessName }"], capture_output=True)
    print(r2.stdout.decode("utf-8", "replace").strip()[:800])

if __name__ == "__main__":
    perpl_ports()
