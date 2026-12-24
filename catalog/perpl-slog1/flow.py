import os
ROOT = r"C:\Perpl_onprem"
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:175]
for n in ("prefect-schedules.err.log", "prefect-schedules.log"):
    p = os.path.join(ROOT, "logs", n)
    if not os.path.isfile(p):
        print("MISS " + n); continue
    lines = [l for l in open(p, "r", errors="replace").read().strip().splitlines() if l.strip()]
    print("==%s n=%d" % (n, len(lines)))
    for l in lines[-6:]:
        print("L|" + cl(l))
