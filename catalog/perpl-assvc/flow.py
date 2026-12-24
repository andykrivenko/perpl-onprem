"""Maps the parent process of the secrets daemon to its Windows service. Read only."""
import subprocess

PS = r"""
foreach ($s in (Get-CimInstance Win32_Service | Where-Object { $_.ProcessId -eq 2364 -or $_.PathName -match 'nssm|prefect|perpl' })) {
  Write-Output ('SVC|' + $s.Name + '|pid=' + $s.ProcessId + '|' + $s.State + '|' + $s.StartName + '|' + $s.PathName)
}
foreach ($p in (Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -eq 2364 -or $_.ProcessId -eq 21092 -or $_.ProcessId -eq 15820 })) {
  Write-Output ('PROC|' + $p.Name + '|' + $p.ProcessId + '|ppid=' + $p.ParentProcessId + '|' + $p.CommandLine)
}
"""


def clean(t):
    return t.encode("ascii", "replace").decode("ascii")


def main():
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", PS],
                       capture_output=True, text=True, errors="replace", timeout=240)
    print("RC " + str(r.returncode))
    for line in (r.stdout or "").splitlines():
        if line.strip():
            print("R " + clean(line)[:300])
    err = (r.stderr or "").strip()
    if err:
        print("ERR " + clean(err)[:300])


if __name__ == "__main__":
    main()
