"""Shows parents and the source that starts secrets daemon processes. Read only."""
import subprocess

PS = r"""
$byId = @{}
foreach ($p in (Get-CimInstance Win32_Process)) { $byId[[int]$p.ProcessId] = $p.Name }
foreach ($x in (Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'keychain|agentsecrets' })) {
  $o = Invoke-CimMethod -InputObject $x -MethodName GetOwner
  $pn = $byId[[int]$x.ParentProcessId]
  Write-Output ('PROC|' + $x.Name + '|' + $x.ProcessId + '|' + $o.Domain + '\\' + $o.User + '|ppid=' + $x.ParentProcessId + '|pname=' + $pn + '|' + $x.CreationDate)
}
foreach ($s in (Get-CimInstance Win32_Service | Where-Object { $_.PathName -match 'keychain|agentsecrets' })) {
  Write-Output ('SVC|' + $s.Name + '|' + $s.State + '|' + $s.StartMode + '|' + $s.StartName + '|' + $s.PathName)
}
try {
  foreach ($t in (Get-ScheduledTask -ErrorAction Stop)) {
    $ex = ($t.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -join ' ; '
    if ($ex -match 'keychain|agentsecrets') { Write-Output ('TASK|' + $t.TaskPath + $t.TaskName + '|' + $t.State + '|' + $ex) }
  }
} catch { Write-Output ('TASKERR|' + $_.Exception.Message) }
try {
  foreach ($f in (Get-ChildItem 'C:\Windows\System32\Tasks' -Recurse -File -ErrorAction SilentlyContinue)) {
    $m = Select-String -Path $f.FullName -Pattern 'keychain-auth|agentsecrets' -List -ErrorAction SilentlyContinue
    if ($m) { Write-Output ('TASKFILE|' + $f.FullName) }
  }
} catch { }
"""


def clean(t):
    return t.encode("ascii", "replace").decode("ascii")


def main():
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                       capture_output=True, text=True, errors="replace", timeout=240)
    print("RC " + str(r.returncode))
    for line in (r.stdout or "").splitlines():
        if line.strip():
            print("R " + clean(line)[:260])
    err = (r.stderr or "").strip()
    if err:
        print("ERR " + clean(err)[:300])


if __name__ == "__main__":
    main()
