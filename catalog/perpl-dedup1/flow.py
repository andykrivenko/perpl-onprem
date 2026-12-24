import subprocess, time

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

q = "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*prefect-schedules*' } | ForEach-Object { [string]$_.ProcessId + '~' + [string]$_.ParentProcessId + '~' + [string]$_.CreationDate }"
print("BEFORE")
for l in runps(q).strip().splitlines()[:8]:
    print("P|" + cl(l))

for p in ("11572", "21944", "6884"):
    runps("Stop-Process -Id " + p + " -Force -ErrorAction SilentlyContinue")
time.sleep(6)
print("AFTER")
for l in runps(q).strip().splitlines()[:8]:
    print("P|" + cl(l))
