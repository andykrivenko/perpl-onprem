"""Состояние после перезапуска движка."""
import os, time, subprocess

BS = chr(92)
Q = chr(34)
LOGP = "C:" + BS + "Perpl_onprem" + BS + "logs" + BS + "opencode.log"
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
ps = ["powershell", "-NoProfile", "-Command",
      "Get-CimInstance Win32_Service -Filter " + Q + "Name='perpl-engine' or Name='perpl-bridge'" + Q + " | ForEach-Object { $p = Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue; " + Q + "$($_.Name)|$($_.State)|$($_.ProcessId)|$(if ($p) { $p.StartTime.ToString('HH:mm:ss') } else { '-' })" + Q + " }"]
r = subprocess.run(ps, capture_output=True)
for ln in (r.stdout or b"").decode("cp866", "replace").splitlines():
    if ln.strip():
        print("  S " + ln.strip().encode("ascii", "replace").decode("ascii")[:70])
ps2 = ["powershell", "-NoProfile", "-Command",
       "Get-CimInstance Win32_Process -Filter " + Q + "Name='keychain-auth.exe'" + Q + " | ForEach-Object { " + Q + "$($_.ProcessId)|$($_.ExecutablePath)" + Q + " }"]
r2 = subprocess.run(ps2, capture_output=True)
rows = [x.strip() for x in (r2.stdout or b"").decode("cp866", "replace").splitlines() if x.strip() and "|" in x]
print("DAEMONS n=" + str(len(rows)))
for x in rows:
    print("  D " + x.encode("ascii", "replace").decode("ascii")[:74])
if os.path.exists(LOGP):
    ls = open(LOGP, encoding="utf-8", errors="replace").read().splitlines()
    print("LOG lines=" + str(len(ls)) + " age=" + str(int(time.time() - os.path.getmtime(LOGP))))
    for ln in ls[-7:]:
        print("  L " + ln.strip().encode("ascii", "replace").decode("ascii")[:74])