import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
cmd = "foreach ($p in Get-CimInstance Win32_Process -Filter " + chr(34) + "Name='keychain-auth.exe'" + chr(34) + ") { $s=Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid; 'D ' + $p.ProcessId + '|' + $s.Sid }; 'SVC ' + (Get-Service -Name AgentSecretsKeychain).Status"
r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
for l in (r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace")).splitlines():
    if l.strip():
        print(clean(l.strip())[:100])
