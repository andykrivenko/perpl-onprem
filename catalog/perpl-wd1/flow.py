import os, re, subprocess

ROOT = r"C:\Perpl_onprem"

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:175]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

for n in ("perpl-bridge","perpl-prefect"):
    c = ("$p = 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\" + n + "\\Parameters'; $v = Get-ItemProperty $p; "
         "Write-Output ('AP=' + [string]$v.AppParameters)")
    t = runps(c).strip()
    t = re.sub(r"[A-Za-z0-9_\-]{28,}", "***", t)
    print("P|" + n + " " + cl(t))

w = os.path.join(ROOT, "tools", "watchdog.ps1")
if os.path.isfile(w):
    src = open(w, "r", errors="replace").read()
    print("WD_SIZE=%d" % len(src))
    hits = [l.strip() for l in src.splitlines() if ("perpl-" in l or "Service" in l or "Start-" in l) and not l.strip().startswith("#")]
    for l in hits[:12]:
        print("W|" + cl(l))
