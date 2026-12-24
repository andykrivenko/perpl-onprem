import os, time
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
def show(p, n, keys):
    print("== " + p)
    if not os.path.exists(p):
        print("   ABSENT")
        return
    try:
        t = open(p, encoding="utf-8", errors="replace").read()
    except Exception as e:
        print("   ERR " + str(e)[:80]); return
    ls = t.splitlines()
    print("   SIZE=" + str(len(t)) + " LINES=" + str(len(ls)))
    hit = 0
    for i, ln in enumerate(ls, 1):
        low = ln.lower()
        if any(k in low for k in keys):
            print("   " + str(i) + " " + ln.strip().encode("ascii", "replace").decode("ascii")[:130])
            hit += 1
            if hit >= n: break
    if hit == 0:
        for j in range(max(0, len(ls)-6), len(ls)):
            print("   z" + str(j+1) + " " + ls[j].strip().encode("ascii", "replace").decode("ascii")[:130])
keys = ["ngrok", "testport", "restart-service", "start-service", "schtasks", "public", "4096", "8099", "8100", "limit", "4222", "5432", "keychain", "postgres", "prefect", "invoke-", "tunnelcount", "service", "last", "state"]
show("C:/Perpl_onprem/ps/watchdog.ps1", 45, keys)
show("C:/Perpl_onprem/catalog/perpl-watchdog/flow.py", 40, keys)
for f in ["watchdog-public.txt", "watchdog-ngrok-zero.txt"]:
    show("C:/Perpl_onprem/state/" + f, 6, keys)
for f in ["watchdog-events.log", "watchdog.log"]:
    p = "C:/Perpl_onprem/logs/" + f
    if not os.path.exists(p): p = "C:/Perpl_onprem/state/" + f
    show(p, 30, ["start", "up", "restart", "fail", "ok", "public"])