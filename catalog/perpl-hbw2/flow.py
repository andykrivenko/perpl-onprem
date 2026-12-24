import os, time, datetime
time.sleep(18)
print("NOWUTC", datetime.datetime.utcnow().strftime("%H:%M:%S"))
h = os.path.join(r"C:\Perpl_onprem", "state", "ops", "session-heartbeat.txt")
ls = open(h, "r").read().splitlines()
print("H0|" + (ls[0][:40] if ls else ""))
print("H1|" + (ls[1][:40] if len(ls) > 1 else ""))
