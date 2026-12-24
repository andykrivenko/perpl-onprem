import os, collections

ROOT = r"C:\Perpl_onprem"

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:175]

p = os.path.join(ROOT, "logs", "nssm-worker.err.log")
raw = open(p, "r", errors="replace").read()
lines = [l for l in raw.splitlines() if l.strip()]
print("NONEMPTY=%d" % len(lines))
cnt = collections.Counter()
for l in lines:
    for k in ("ConnectionResetError", "ServerDisconnectedError", "Traceback", "CancelledError", "httpx", "TimeoutException", "Error"):
        if k in l:
            cnt[k] += 1
print("CNT=" + str(dict(cnt)))
for l in lines[-10:]:
    print("L|" + cl(l))
print("MON")
for l in open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()[-2:]:
    print("H|" + cl(l))
