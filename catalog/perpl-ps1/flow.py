import subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:160]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

r = runps("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*prefect-schedules*' } | ForEach-Object { [string]$_.ProcessId + '~' + [string]$_.ParentProcessId + '~' + [string]$_.CreationDate + '~' + $_.Name + '~' + $_.CommandLine }")
for l in r.strip().splitlines()[:6]:
    print("P|" + cl(l))
