import os
ROOT = r"C:\Perpl_onprem"
p = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
print("HB=%r" % open(p, "r").read())
print("ALIVE")
