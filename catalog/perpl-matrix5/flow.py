import subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

SV = ["perpl-bridge","perpl-limit","perpl-prefect","perpl-worker","perpl-engine","AgentSecretsKeychain","AgentSecretsPostgres","AgentSecretsAPI","AgentSecretsOpaque","ngrok"]
for n in SV:
    c = ("$s=Get-CimInstance Win32_Service -Filter \"Name='" + n + "'\"; $pidv=$s.ProcessId; "
         "$ports=@(); if ($pidv) { $ports = (Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.OwningProcess -eq $pidv } | ForEach-Object { [string]$_.LocalPort } | Sort-Object -Unique) }; "
         "'pid=' + [string]$pidv + ' ports=' + ($ports -join ',')")
    print("S|" + n + " " + cl(runps(c).strip()))

h = runps("try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8099/' -UseBasicParsing -TimeoutSec 6 } catch { $r = $_.Exception.Response }; if ($r) { 'code=' + [string][int]$r.StatusCode + ' wwwauth=' + [string]$r.Headers['WWW-Authenticate'] } else { 'none' }")
print("H8099 " + cl(h.strip()))
