import os, datetime
from prefect import flow

@flow(name="perpl-heartbeat")
def perpl_heartbeat():
    root = r"C:\Perpl_onprem"
    p = os.path.join(root, "state", "ops", "session-heartbeat.txt")
    d = os.path.dirname(p)
    if not os.path.isdir(d):
        os.makedirs(d)
    prev = ""
    agent = "agent=unknown"
    if os.path.isfile(p):
        for l in open(p, "r").read().splitlines():
            if l.startswith("agent="):
                agent = l
            elif l.startswith("auto_prev="):
                pass
            elif l and not prev:
                prev = l.split(" ")[0]
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = now + " working\nauto_prev=" + prev + "\n" + agent + "\n"
    open(p, "w").write(body)
    print("HB_WRITE=" + repr(body))
