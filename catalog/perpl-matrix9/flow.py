import subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

SV = ["perpl-bridge","perpl-prefect","AgentSecretsAPI","AgentSecretsPostgres"]
for n in SV:
    c = ("$s = Get-CimInstance Win32_Service | Where-Object { $_.Name -eq '" + n + "' }; $pv = [int]$s.ProcessId; "
         "$ids = @($pv); "
         "$k1 = Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $pv }; "
         "foreach ($k in $k1) { $ids += [int]$k.ProcessId; "
         "$k2 = Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $k.ProcessId }; "
         "foreach ($g in $k2) { $ids += [int]$g.ProcessId } }; "
         "$ports = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $ids -contains [int]$_.OwningProcess } | ForEach-Object { [string]$_.LocalPort } | Sort-Object -Unique; "
         "Write-Output ('ids=' + ($ids -join ',') + ' ports=' + ($ports -join ','))")
    print("S|" + n + " " + cl(runps(c).strip()))
