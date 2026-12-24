import os, subprocess

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

print("HB=%r" % open(HB, "r").read())
r = runps("sc.exe qfailure perpl-bridge")
for l in r.splitlines()[:10]:
    print("Q|" + cl(l))
d = runps("& 'C:\\Perpl_onprem\\tools\\nssm.exe' dump perpl-bridge")
for l in d.splitlines():
    if "AppExit" in l or "AppRestartDelay" in l or "AppThrottle" in l:
        print("D|" + cl(l.strip()))
