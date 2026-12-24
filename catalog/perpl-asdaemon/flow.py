"""Shows which accounts own the secrets daemon and CLI processes. Read only."""
import subprocess

PS = (
    "$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'keychain|agentsecrets' }; "
    "foreach ($x in $p) { $o = Invoke-CimMethod -InputObject $x -MethodName GetOwner; "
    "Write-Output ($x.Name + '|' + $x.ProcessId + '|' + $o.Domain + '\\' + $o.User + '|' + $x.CreationDate) }"
)


def clean(t):
    return t.encode("ascii", "replace").decode("ascii")


def main():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", PS], capture_output=True, text=True,
                       errors="replace", timeout=180)
    print("RC " + str(r.returncode))
    for line in (r.stdout or "").splitlines():
        if line.strip():
            print("P " + clean(line)[:200])
    err = (r.stderr or "").strip()
    if err:
        print("ERR " + clean(err)[:300])


if __name__ == "__main__":
    main()
