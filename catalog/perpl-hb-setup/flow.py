import os, sys, datetime, subprocess, hashlib, time

ROOT = r"C:\Perpl_onprem"
OPS = os.path.join(ROOT, "state", "ops")
HB = os.path.join(OPS, "session-heartbeat.txt")
HBDIR = os.path.join(ROOT, "catalog", "perpl-heartbeat")
HBF = os.path.join(HBDIR, "flow.py")

if not os.path.isdir(OPS):
    os.makedirs(OPS)
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working\nagent=" + now + " status=setting-up\n")
f.close()
print("HB=%r" % open(HB, "r").read())

HBF_TEXT = """import os, datetime
from prefect import flow

@flow(name="perpl-heartbeat")
def perpl_heartbeat():
    root = r"C:\\Perpl_onprem"
    p = os.path.join(root, "state", "ops", "session-heartbeat.txt")
    d = os.path.dirname(p)
    if not os.path.isdir(d):
        os.makedirs(d)
    prev = ""
    agent = "agent=unknown"
    if os.path.isfile(p):
        for l in open(p, "r").read().splitlines():
            if l.startswith("agent="):
                agent = l
            elif l.startswith("auto_prev="):
                pass
            elif l and not prev:
                prev = l.split(" ")[0]
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = now + " working\\nauto_prev=" + prev + "\\n" + agent + "\\n"
    open(p, "w").write(body)
    print("HB_WRITE=" + repr(body))
"""
if not os.path.isdir(HBDIR):
    os.makedirs(HBDIR)
open(HBF, "w").write(HBF_TEXT)
hb = open(HBF, "rb").read()
print("HBF_SIZE=%d HBF_SHA=%s" % (len(hb), hashlib.sha256(hb).hexdigest().upper()))

c = subprocess.run([sys.executable, "-c", "import py_compile,sys; py_compile.compile(sys.argv[1], doraise=True); print('PY_OK')", HBF], capture_output=True)
print("PYC=%s" % c.stdout.decode("cp1251", "replace").strip())
print("PYCERR=%r" % c.stderr.decode("cp1251", "replace")[-300:])

ps = "$ac=New-ScheduledTaskAction -Execute 'C:\\Perpl_onprem\\bin\\prefect-run.cmd' -Argument 'flow perpl-heartbeat'; $tr=New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(2)) -RepetitionInterval (New-TimeSpan -Minutes 10) -RepetitionDuration (New-TimeSpan -Days 3650); $pr=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest; $st=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5); Register-ScheduledTask -TaskName 'perpl-heartbeat' -Action $ac -Trigger $tr -Principal $pr -Settings $st -Force | Out-Null; 'REGISTERED'"
o = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)
print("REG=%r" % o.stdout.decode("cp1251", "replace").strip())
print("REGERR=%r" % o.stderr.decode("cp1251", "replace")[-200:])

subprocess.run(["powershell", "-NoProfile", "-Command", "Start-ScheduledTask -TaskName 'perpl-heartbeat'"], capture_output=True)
time.sleep(25)
q = "$i=Get-ScheduledTaskInfo -TaskName 'perpl-heartbeat'; $t=Get-ScheduledTask -TaskName 'perpl-heartbeat'; 'STATE=' + $t.State + ' LAST=' + $i.LastRunTime + ' RES=' + $i.LastTaskResult + ' NEXT=' + $i.NextRunTime"
o2 = subprocess.run(["powershell", "-NoProfile", "-Command", q], capture_output=True)
print("TASK=%r" % o2.stdout.decode("cp1251", "replace").strip())
print("HB2=%r" % open(HB, "r").read())