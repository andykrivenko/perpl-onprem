import subprocess

PS = r"""$d='C:\Perpl_onprem'
$p="$d\releases\as-server-src\agentsecrets-server-main\.env"
Write-Output ('WHO ' + [System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
Write-Output ('ENV_EXISTS ' + (Test-Path $p))
try { $c = Get-Content $p -ErrorAction Stop; Write-Output ('ENV_LINES ' + $c.Count) } catch { Write-Output ('ENV_READERR ' + $_.Exception.Message) }
Write-Output ('BINDIR ' + (Test-Path "$d\releases\pgsql\bin\pg_dump.exe"))
Get-ChildItem "$d\state\backups" -Filter *.dump -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 12 | ForEach-Object { Write-Output ('DUMP ' + $_.Name + ' ' + $_.Length + ' ' + $_.LastWriteTime.ToString('s')) }
Get-Process pg_dump -ErrorAction SilentlyContinue | ForEach-Object { Write-Output ('PGPID ' + $_.Id) }
"""

r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                   capture_output=True, text=True, errors="replace", timeout=240)
for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
    print(line.encode("ascii","replace").decode("ascii")[:300])
print("RC 0")
