"""Состояние служб движка и моста со временем старта процесса."""
import time, subprocess

Q = chr(34)
ps = ["powershell", "-NoProfile", "-Command",
      "Get-CimInstance Win32_Service -Filter " + Q + "Name='perpl-engine' or Name='perpl-bridge'" + Q + " | ForEach-Object { $p = Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue; " + Q + "$($_.Name)|$($_.State)|$($_.ProcessId)|$($_.StartName)|$(if ($p) { $p.StartTime.ToString('HH:mm:ss') } else { '-' })" + Q + " }"]
r = subprocess.run(ps, capture_output=True)
txt = (r.stdout or b"").decode("cp866", "replace")
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()) + " rc=" + str(r.returncode))
for ln in txt.splitlines():
    if ln.strip():
        print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:80])