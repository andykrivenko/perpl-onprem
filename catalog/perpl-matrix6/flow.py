import subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

SV = ["perpl-bridge","perpl-limit","perpl-prefect","perpl-worker","AgentSecretsKeychain","AgentSecretsAPI","AgentSecretsOpaque","ngrok"]
for n in SV:
    c = ("$s = Get-CimInstance Win32_Service | Where-Object { $_.Name -eq '" + n + "' }; $pv = $s.ProcessId; "
         "$ports = @(); if ($pv) { $ports = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -eq $pv } | ForEach-Object { [string]$_.LocalPort } | Sort-Object -Unique }; "
         "Write-Output ('pid=' + [string]$pv + ' ports=' + ($ports -join ','))")
    print("S|" + n + " " + cl(runps(c).strip()))
