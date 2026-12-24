import subprocess
import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
LOG = "C:" + B + "Perpl_onprem" + B + "logs" + B + "as-api.out.log"
ROOT = "C:" + B + "Perpl_onprem"
PS = []
PS.append("Get-Content -Path '" + LOG + "' -Tail 8 | ForEach-Object { 'LOG ' + $_.Substring(0, [Math]::Min(160, $_.Length)) }")
PS.append("Get-ChildItem -Path '" + ROOT + "' -Recurse -File -Include *.ps1,*.cmd,*.py,*.json,*.yml,*.yaml -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch 'releases|node_modules|pgsql|venv|site-packages' } | Select-String -Pattern 'v1/models' -SimpleMatch -List | Select-Object -First 12 | ForEach-Object { 'HIT ' + $_.Path + ':' + $_.LineNumber + ' | ' + $_.Line.Trim().Substring(0, [Math]::Min(120, $_.Line.Trim().Length)) }")
PS.append("Get-ScheduledTask | ForEach-Object { $a = ($_.Actions | ForEach-Object { '' + $_.Execute + ' ' + $_.Arguments }) -join '; '; if ($a -match 'models|probe|key') { 'TASK ' + $_.TaskName + ' | ' + $_.State + ' | ' + $a.Substring(0, [Math]::Min(140, $a.Length)) } }")
PS.append("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'v1/models|key-probe|keyprobe' } | ForEach-Object { 'PRC ' + $_.ProcessId + ' | ' + $_.CommandLine.Substring(0, [Math]::Min(150, $_.CommandLine.Length)) }")
PS.append("netstat -ano -p TCP | Select-String ':8000' | Select-Object -First 8 | ForEach-Object { 'NET ' + $_.Line.Trim() }")

@flow(name="perpl-d404")
def perpl_d404():
    for cmd in PS:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
        out = r.stdout.decode("utf-8", "replace")
        for line in out.splitlines():
            if line.strip():
                print(line.strip()[:230])
    print("DONE")

if __name__ == "__main__":
    perpl_d404()
