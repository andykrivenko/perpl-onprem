import os, datetime
ROOT = r"C:\Perpl_onprem"
print("NOW=%s" % datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
print("HB=%r" % open(os.path.join(ROOT, "state", "ops", "session-heartbeat.txt"), "r").read())
print("CMD=" + open(os.path.join(ROOT, "bin", "start-prefect-schedules.cmd"), "r", errors="replace").read().replace("\r", " ").replace("\n", " | ")[:300])
