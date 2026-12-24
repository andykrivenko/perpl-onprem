import os, time, datetime
time.sleep(18)
print("NOWUTC", datetime.datetime.utcnow().strftime("%H:%M:%S"))
h = os.path.join(r"C:\Perpl_onprem", "state", "ops", "session-heartbeat.txt")
ls = open(h, "r").read().splitlines()
print("L0", (ls[0][:40] if ls else ""))
print("L1", (ls[1][:40] if len(ls) > 1 else ""))
print("L2", (ls[2][:40] if len(ls) > 2 else ""))
