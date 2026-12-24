import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
def ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
    return (r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace"))
q = "Get-CimInstance Win32_Process -Filter " + chr(34) + "Name='keychain-auth.exe'" + chr(34) + " | ForEach-Object { $s=Invoke-CimMethod -InputObject $_ -MethodName GetOwnerSid; $o=Invoke-CimMethod -InputObject $_ -MethodName GetOwner; 'D ' + $_.ProcessId + '|' + $o.Domain + '|' + $o.User + '|' + $s.Sid }"
for l in ps(q).splitlines():
    if l.strip().startswith("D "):
        print(clean(l.strip())[:110])
print("--kill")
k = ps("$p = Get-Process -Id 10460 -ErrorAction SilentlyContinue; if ($p) { & taskkill.exe /F /PID 10460 | Out-Null; 'KILL sent' } else { 'NOT RUNNING' }")
print(clean(k.strip())[:80])
print("--after")
for l in ps(q).splitlines():
    if l.strip().startswith("D "):
        print(clean(l.strip())[:110])
st = ps("$s = Get-Service -Name AgentSecretsKeychain; 'SVC ' + $s.Status")
print(clean(st.strip())[:60])
