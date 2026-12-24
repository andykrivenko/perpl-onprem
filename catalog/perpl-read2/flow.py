import os, datetime
ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working")
f.close()
print("HB=%r" % open(HB, "r").read())
p = os.path.join(ROOT, "tools", "prefect-schedules.py")
b = open(p, "rb").read()
print("SIZE=%d" % len(b))
for l in b.decode("latin-1").splitlines():
    print("P|" + "".join(c if 32 <= ord(c) < 127 else "." for c in l))
