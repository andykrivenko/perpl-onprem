import subprocess
def ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
    return (r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace"))
cmd = "Get-CimInstance Win32_Service | Where-Object { $_.Name -like 'AgentSecrets*' } | ForEach-Object { 'S ' + $_.Name + '|' + $_.PathName }"
for l in ps(cmd).splitlines():
    if l.strip().startswith("S "):
        print(l.strip()[:150])
