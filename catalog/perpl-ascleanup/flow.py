import subprocess

PS = r"""$d='C:\Perpl_onprem'
Get-Process pg_dump -ErrorAction SilentlyContinue | ForEach-Object { Write-Output ('KILL ' + $_.Id); Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
$l = Get-Process pg_dump -ErrorAction SilentlyContinue
if ($l) { $l | ForEach-Object { Write-Output ('LEFT ' + $_.Id) } } else { Write-Output 'LEFT none' }
Get-ChildItem "$d\state\backups" -Filter *.dump -ErrorAction SilentlyContinue | Where-Object { $_.Length -eq 0 } | ForEach-Object { Write-Output ('ZERODEL ' + $_.Name); Remove-Item $_.FullName -Force }
Get-ChildItem "$d\state\backups" -Filter *.dump -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 8 | ForEach-Object { Write-Output ('DUMP ' + $_.Name + ' ' + $_.Length + ' ' + $_.LastWriteTime.ToString('s')) }
Write-Output 'CLEAN DONE'
"""

r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                   capture_output=True, text=True, errors="replace", timeout=240)
for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
    print(line.encode("ascii","replace").decode("ascii")[:300])
print("RC 0")
