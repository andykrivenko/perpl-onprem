import os, json, urllib.request, glob, datetime

ROOT = r"C:\Perpl_onprem"
def get(u):
    try:
        with urllib.request.urlopen(u, timeout=8) as r:
            return r.read().decode("utf-8", "replace")
    except Exception as e:
        return "ERR " + str(e)[:80]

d = get("http://127.0.0.1:4200/api/deployments")
try:
    j = json.loads(d)
    for x in j[:8]:
        print("DEP=%s id=%s" % (x.get("name"), str(x.get("id"))[:8]))
except Exception as e:
    print("DEPRAW=%s" % d[:200])

fr = get("http://127.0.0.1:4200/api/flow_runs?limit=6&sort=EXPECTED_START_TIME_DESC")
try:
    j = json.loads(fr)
    for x in j[:6]:
        print("RUN=%s st=%s exp=%s" % (x.get("name"), x.get("state_type"), str(x.get("expected_start_time"))[:19]))
except Exception as e:
    print("RUNRAW=%s" % fr[:300])

print("LOGS=%r" % [os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "state", "*sched*"))][:6])
print("LOGS2=%r" % [os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "logs", "*"))][:8])
print("NOW=%s" % datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
