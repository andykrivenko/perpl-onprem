import os, glob
ROOT = r"C:\Perpl_onprem"
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:165]
for name in ("watchdog.log", "watchdog-engine.log"):
    p = os.path.join(ROOT, "logs", name)
    if not os.path.isfile(p):
        print("MISS " + name); continue
    lines = [l for l in open(p, "r", errors="replace").read().strip().splitlines() if l.strip()]
    print("==" + name + " n=" + str(len(lines)))
    for l in lines[-5:]:
        print("L|" + cl(l))
