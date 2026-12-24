import os
h = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"
for l in open(h, "r").read().splitlines()[:3]:
    print("H|" + l[:80])
m = "C:/Perpl_onprem/state/ops/hb_monitor.log"
ls = open(m, "r", errors="replace").read().splitlines()
print("MON", len(ls))
for l in ls[-2:]:
    print("M|" + l[:100])
import datetime
print("NOW", datetime.datetime.utcnow().strftime("%H:%M:%S"))
