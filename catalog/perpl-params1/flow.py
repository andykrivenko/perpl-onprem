import os, re, subprocess

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def mask(t):
    return re.sub(r"[A-Za-z0-9_\-]{28,}", "***", t)

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

print("HB=%r" % open(HB, "r").read())
for n in ("perpl-limit","AgentSecretsKeychain"):
    c = ("$p = 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\" + n + "\\Parameters'; "
         "$v = Get-ItemProperty $p -ErrorAction SilentlyContinue; "
         "Write-Output ('AP=' + [string]$v.AppParameters + ' AD=' + [string]$v.AppDirectory)")
    print("P|" + n + " :: " + cl(mask(runps(c).strip())))
