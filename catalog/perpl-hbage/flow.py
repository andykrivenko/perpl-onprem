import datetime, time, os
h = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"
for l in open(h, "r").read().splitlines()[:3]:
    print("H|" + l[:80])
st = os.stat(h)
print("MTIME_UTC", time.strftime("%H:%M:%S", time.gmtime(st.st_mtime)))
print("NOW_UTC", datetime.datetime.now(datetime.timezone.utc).strftime("%H:%M:%S"))
