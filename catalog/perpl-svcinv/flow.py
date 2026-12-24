import subprocess
import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PS = "$s=Get-CimInstance Win32_Service | Where-Object {$_.Name -match 'perpl|ngrok|AgentSecrets|prefect'} | Select-Object Name,State,StartMode,StartName,PathName; $s | ForEach-Object { 'SVC ' + $_.Name + ' | ' + $_.State + ' | ' + $_.StartMode + ' | ' + $_.StartName + ' | ' + $_.PathName }; $t=Get-ScheduledTask | Where-Object {$_.TaskName -match 'perpl'} | ForEach-Object { 'TASK ' + $_.TaskName + ' | ' + $_.State + ' | ' + $_.TaskPath }; $t"

@flow(name="perpl-svcinv")
def perpl_svcinv():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", PS], capture_output=True)
    out = r.stdout.decode("utf-8", "replace")
    for line in out.splitlines():
        line = line.strip()
        if line:
            print(line[:220])
    print("RC " + str(r.returncode))

if __name__ == "__main__":
    perpl_svcinv()
