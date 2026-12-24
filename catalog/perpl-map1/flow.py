import subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

cmd = ("$svc = @{}; Get-CimInstance Win32_Service | Where-Object { $_.ProcessId -gt 0 } | ForEach-Object { $svc[[int]$_.ProcessId] = $_.Name }; "
       "$procs = @{}; Get-CimInstance Win32_Process | ForEach-Object { $procs[[int]$_.ProcessId] = [int]$_.ParentProcessId }; "
       "foreach ($port in 4096,4200,5432,8000,8099,8702,4040) { "
       "$conn = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue | Select-Object -First 1; "
       "if (-not $conn) { Write-Output ([string]$port + ' none'); continue }; "
       "$cur = [int]$conn.OwningProcess; $name = '?'; $chain = @(); "
       "for ($i = 0; $i -lt 5; $i++) { $chain += [string]$cur; if ($svc.ContainsKey($cur)) { $name = $svc[$cur]; break }; if (-not $procs.ContainsKey($cur)) { break }; $nxt = $procs[$cur]; if ($nxt -le 4) { break }; $cur = $nxt }; "
       "Write-Output ([string]$port + ' pid=' + ($chain -join '>') + ' svc=' + $name) }")
for l in runps(cmd).strip().splitlines()[:10]:
    print("M|" + cl(l))
