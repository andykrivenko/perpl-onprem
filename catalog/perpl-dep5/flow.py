import os, time, datetime

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
CMD = os.path.join(ROOT, "bin", "start-prefect-schedules.cmd")
WD = os.path.join(ROOT, "state", "watchdog-schedules-start.txt")

print("CMD=" + open(CMD, "r", errors="replace").read().replace("\r", " ").replace("\n", " | ")[:400])
if os.path.isfile(WD):
    print("WD=" + open(WD, "r", errors="replace").read()[:80])
time.sleep(50)
print("NOW=%s" % datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
print("HB=%r" % open(HB, "r").read())
