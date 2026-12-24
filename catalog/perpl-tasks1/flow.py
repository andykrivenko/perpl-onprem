import subprocess
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]
def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")
r = runps("Get-ScheduledTask | Where-Object { $_.TaskName -match 'perpl|PerplTest' } | ForEach-Object { $_.TaskName + '~' + [string]$_.State + '~' + (($_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments }) -join ';') + '~' + [string]$_.Triggers[0].CimClass.CimClassName }")
for l in r.strip().splitlines()[:14]:
    print("T|" + cl(l))
