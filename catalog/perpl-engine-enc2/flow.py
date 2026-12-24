import subprocess, json

P = r"C:\Perpl_onprem\tools\watchdog-engine.ps1"
LOG = r"C:\Perpl_onprem\logs\watchdog-engine.log"
SNAP = r"C:\Perpl_onprem\state\engine-lastgood.json"

def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

d = open(LOG, "rb").read().decode("latin-1").splitlines()
print("LOG_LINES=%d" % len(d))
for l in d[-14:]:
    print("L|" + clean(l))

cmd = r"$k=Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Services\perpl-engine\Parameters' -Name 'AppParameters' -ErrorAction Stop; [string]$k.AppParameters"
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd], capture_output=True)
print("GP_RC=%d GP_OUT=%r" % (r.returncode, r.stdout))
print("GP_ERR=%r" % r.stderr[:200])

cmd2 = r". 'C:\Perpl_onprem\tools\watchdog-engine.ps1' -Init" 
q = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", P, "-Init"], capture_output=True)
print("INIT_RC=%d" % q.returncode)
d2 = open(LOG, "rb").read().decode("latin-1").splitlines()
print("LOG2_LINES=%d" % len(d2))
for l in d2[-6:]:
    print("M|" + clean(l))

b = open(SNAP, "rb").read()
print("SNAP_LEN=%d SNAP_NUL=%d" % (len(b), b.count(0)))
