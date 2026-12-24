import subprocess
import sys
from prefect import flow

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

CMD = "$root='C:\\Perpl_onprem'; Get-ChildItem -Path $root -Directory | ForEach-Object { $f=Get-ChildItem -Path $_.FullName -Recurse -File -ErrorAction SilentlyContinue; $s=($f | Measure-Object -Property Length -Sum); 'DIR ' + $_.Name + ' | files=' + $f.Count + ' | bytes=' + [int64]$s.Sum }; Get-ChildItem -Path $root -File | ForEach-Object { 'ROOTF ' + $_.Name + ' | ' + $_.Length }"

@flow(name="perpl-repolist")
def perpl_repolist():
    r = subprocess.run(["powershell", "-NoProfile", "-Command", CMD], capture_output=True)
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        if line.strip():
            print(line.strip()[:200])
    print("LISTDONE")

if __name__ == "__main__":
    perpl_repolist()
