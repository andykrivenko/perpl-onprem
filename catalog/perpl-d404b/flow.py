import subprocess
import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

B = chr(92)
ROOT = "C:" + B + "Perpl_onprem"
CATCH = "$end=(Get-Date).AddSeconds(40); $seen=@{}; while((Get-Date) -lt $end){ $c=Get-NetTCPConnection -RemotePort 8000 -ErrorAction SilentlyContinue; foreach($x in $c){ $k='' + $x.OwningProcess; if(-not $seen.ContainsKey($k)){ $seen[$k]=1; $p=Get-Process -Id $x.OwningProcess -ErrorAction SilentlyContinue; $cmd=''; try { $cmd=(Get-CimInstance Win32_Process -Filter ('ProcessId=' + $x.OwningProcess)).CommandLine } catch {}; if($cmd -eq $null){$cmd=''}; 'CAUGHT ' + $x.OwningProcess + ' | ' + $p.ProcessName + ' | ' + $x.State + ' | ' + $cmd.Substring(0,[Math]::Min(160,$cmd.Length)) } }; Start-Sleep -Milliseconds 40 }; 'CATCHDONE'"
PROBE = "Get-ChildItem -Path '" + ROOT + "' -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'probe|health' -and $_.FullName -notmatch 'releases|site-packages|node_modules' } | Select-Object -First 10 | ForEach-Object { 'FILE ' + $_.FullName + ' | ' + $_.Length }"
BASE = "Get-ChildItem -Path '" + ROOT + "' -Recurse -File -Include *.py,*.ps1,*.cmd,*.json,*.ts,*.js -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch 'releases|site-packages|node_modules|pgsql' } | Select-String -Pattern '127.0.0.1:8000' -SimpleMatch -List | Select-Object -First 12 | ForEach-Object { 'B8000 ' + $_.Path + ':' + $_.LineNumber + ' | ' + $_.Line.Trim().Substring(0,[Math]::Min(110,$_.Line.Trim().Length)) }"

@flow(name="perpl-d404b")
def perpl_d404b():
    for cmd in [CATCH, PROBE, BASE]:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
        out = r.stdout.decode("utf-8", "replace")
        for line in out.splitlines():
            if line.strip():
                print(line.strip()[:230])
    print("DONE2")

if __name__ == "__main__":
    perpl_d404b()
