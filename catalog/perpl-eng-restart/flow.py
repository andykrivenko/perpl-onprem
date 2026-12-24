"""Перезапуск движка и замер критерия шага 3."""
import os, time, subprocess

BS = chr(92)
Q = chr(34)
LOGP = "C:" + BS + "Perpl_onprem" + BS + "logs" + BS + "opencode.log"

def dcount():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Process -Filter " + Q + "Name='keychain-auth.exe'" + Q + " | ForEach-Object { " + Q + "$($_.ProcessId)|$($_.ExecutablePath)" + Q + " }"]
    r = subprocess.run(ps, capture_output=True)
    rows = [x.strip() for x in (r.stdout or b"").decode("cp866", "replace").splitlines() if x.strip() and "|" in x]
    return rows

def eng():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Service -Filter " + Q + "Name='perpl-engine'" + Q + " | ForEach-Object { " + Q + "$($_.State)|$($_.ProcessId)" + Q + " }"]
    r = subprocess.run(ps, capture_output=True)
    v = (r.stdout or b"").decode("cp866", "replace").strip()
    return v.splitlines()[0].strip() if v else "?"

print("T0=" + time.strftime("%H:%M:%S", time.gmtime()) + " eng=" + eng() + " daemons=" + str(len(dcount())))
sz0 = os.path.getsize(LOGP) if os.path.exists(LOGP) else -1
print("LOG_BEFORE sz=" + str(sz0))
ps = ["powershell", "-NoProfile", "-Command", "Restart-Service -Name perpl-engine -Force; Start-Sleep -Seconds 3; (Get-Service perpl-engine).Status"]
r = subprocess.run(ps, capture_output=True)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("cp866", "replace")
print("RESTART rc=" + str(r.returncode) + " :: " + " ".join(out.split())[:60].encode("ascii", "replace").decode("ascii"))
time.sleep(25)
rows = dcount()
print("T1=" + time.strftime("%H:%M:%S", time.gmtime()) + " eng=" + eng() + " daemons=" + str(len(rows)))
for x in rows:
    print("  " + x.encode("ascii", "replace").decode("ascii")[:74])
