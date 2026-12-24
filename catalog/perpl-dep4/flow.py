import os, json, urllib.request, datetime

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")

body = json.dumps({"limit": 10, "sort": "EXPECTED_START_TIME_DESC",
                   "flows": {"operator": "or_", "flow_runs": {"operator": "and_", "name": {"like_": "perpl-heartbeat"}}}}).encode()
req = urllib.request.Request("http://127.0.0.1:4200/api/flow_runs/filter", data=body, headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    for x in j[:10]:
        st = (x.get("state") or {}).get("type")
        print("RUN st=%s exp=%s name=%s" % (st, str(x.get("expected_start_time"))[:19], x.get("name")))
except Exception as e:
    print("ERR " + str(e)[:120])

print("NOW=%s" % datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
print("HB=%r" % open(HB, "r").read())
