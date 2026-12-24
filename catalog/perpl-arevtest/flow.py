import subprocess

PS = r"""
$ErrorActionPreference='SilentlyContinue'
$svc = Get-Service -Name 'AgentSecretsKeychain' -ErrorAction SilentlyContinue
if ($svc) { Write-Output ("SVC status=" + $svc.Status + " starttype=" + $svc.StartType) } else { Write-Output "SVC notfound" }
Write-Output "=== procs before"
Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'" | ForEach-Object {
  $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner
  Write-Output ("P pid=" + $_.ProcessId + " owner=" + $o.Domain + "\" + $o.User + " start=" + $_.CreationDate + " exe=" + $_.ExecutablePath)
}
if (-not $svc -or $svc.Status -ne 'Running') {
  Write-Output "ABORT service-not-running no kill performed"
} else {
  $targets = @()
  Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'" | ForEach-Object {
    $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner
    $who = $o.Domain + "\" + $o.User
    if ($who -notmatch 'NT AUTHORITY' -and $who -notmatch 'SYSTEM') { $targets += [pscustomobject]@{ pid = $_.ProcessId; who = $who; exe = $_.ExecutablePath } }
  }
  if ($targets.Count -eq 0) { Write-Output "KILL none-found" }
  foreach ($t in $targets) {
    try { Stop-Process -Id $t.pid -Force -ErrorAction Stop; Write-Output ("KILLED pid=" + $t.pid + " owner=" + $t.who + " exe=" + $t.exe) }
    catch { Write-Output ("KILLFAIL pid=" + $t.pid + " err=" + $_.Exception.Message) }
  }
  Start-Sleep -Seconds 3
  Write-Output "=== procs after"
  Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'" | ForEach-Object {
    $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner
    Write-Output ("P pid=" + $_.ProcessId + " owner=" + $o.Domain + "\" + $o.User + " start=" + $_.CreationDate + " exe=" + $_.ExecutablePath)
  }
  $svc2 = Get-Service -Name 'AgentSecretsKeychain' -ErrorAction SilentlyContinue
  Write-Output ("SVC after=" + $svc2.Status)
}
Write-Output "=== DONE"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=300)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:400])
    print("RC " + str(r.returncode))
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
