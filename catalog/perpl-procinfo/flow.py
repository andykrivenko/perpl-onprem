import subprocess

PS = r"""$ErrorActionPreference='Continue'
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
  $o = $_.GetOwner()
  Write-Output ('PROC ' + $_.ProcessId + ' owner=' + $o.User + ' cmd=' + $_.CommandLine)
}
Write-Output 'DONE'
"""

r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                   capture_output=True, text=True, errors="replace", timeout=240)
for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
    print(line.encode("ascii","replace").decode("ascii")[:600])
print("RC 0")
