import subprocess, winreg, time

NSSM = r"C:\Perpl_onprem\tools\nssm.exe"
SVC = "perpl-wdtest"
VAL = r"/c C:\Perpl_onprem\bin\start-opencode.cmd"

def run(args):
    return subprocess.run(args, capture_output=True)

ps = ["powershell", "-NoProfile", "-Command", "([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)"]
a = run(ps).stdout.decode("cp1251", "replace").strip()
print("ADMIN=%r" % a)
if a.lower() != "true":
    print("SKIP=not_admin")
    raise SystemExit(0)

def readval():
    path = "SYSTEM\\CurrentControlSet\\Services\\" + SVC + "\\Parameters"
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path)
    return winreg.QueryValueEx(k, "AppParameters")

r = run([NSSM, "install", SVC, r"C:\Windows\System32\cmd.exe"])
print("INSTALL_RC=%d OUT=%r" % (r.returncode, r.stdout[:100]))
r = run([NSSM, "set", SVC, "Start", "SERVICE_DEMAND_START"])
print("DEMAND_RC=%d" % r.returncode)
r = run([NSSM, "set", SVC, "AppParameters", VAL])
print("SET_RC=%d OUT=%r ERR=%r" % (r.returncode, r.stdout[:90], r.stderr[:90]))
time.sleep(2)
try:
    v, t = readval()
    print("READ_TYPE=%d READ=%r" % (t, v))
    print("MATCH=%s LEN=%d" % (str(v == VAL), len(v)))
except Exception as ex:
    print("READ_ERR=%r" % str(ex))

r = run([NSSM, "remove", SVC, "confirm"])
print("REMOVE_RC=%d OUT=%r" % (r.returncode, r.stdout[:120]))
time.sleep(2)
try:
    readval()
    print("STILL_PRESENT=yes")
except Exception:
    print("STILL_PRESENT=no")
