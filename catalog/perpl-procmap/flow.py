import datetime
import subprocess
import sys
import time
import shutil
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
HB = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "session-heartbeat.txt"
PS1 = "Get-CimInstance Win32_Service | Where-Object {$_.Name -match 'perpl|ngrok|AgentSecrets'} | ForEach-Object { 'SVC ' + $_.Name + ' | pid=' + $_.ProcessId + ' | ' + $_.State }"
PS2 = "Get-CimInstance Win32_Process | Where-Object {$_.Name -match 'node|python|opencode|ngrok|nssm|postgres|pg_ctl'} | ForEach-Object { $c = $_.CommandLine; if ($c -eq $null) { $c = '' }; 'PRC ' + $_.ProcessId + ' | ppid=' + $_.ParentProcessId + ' | ' + $_.Name + ' | ' + $c.Substring(0, [Math]::Min(150, $c.Length)) }"

@flow(name="perpl-procmap")
def perpl_procmap():
    with open(HB, "r", encoding="utf-8", errors="replace") as f:
        old = f.read().strip()
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(HB, HB + ".bak-" + ts)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = old.split(" ", 1)
    rest = parts[1] if len(parts) > 1 else "status=working"
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(now + " " + rest + chr(10))
    print("HB " + now)
    r1 = subprocess.run(["powershell", "-NoProfile", "-Command", PS1], capture_output=True)
    for line in r1.stdout.decode("utf-8", "replace").splitlines():
        if line.strip():
            print(line.strip()[:180])
    r2 = subprocess.run(["powershell", "-NoProfile", "-Command", PS2], capture_output=True)
    for line in r2.stdout.decode("utf-8", "replace").splitlines():
        if line.strip():
            print(line.strip()[:200])

if __name__ == "__main__":
    perpl_procmap()
