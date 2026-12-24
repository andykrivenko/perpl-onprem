import os

ROOT = r"C:\Perpl_onprem"

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:180]

for f in ("nssm-worker.out.log", "nssm-worker.err.log"):
    p = os.path.join(ROOT, "logs", f)
    if not os.path.isfile(p):
        print("MISS " + f)
        continue
    lines = open(p, "r", errors="replace").read().strip().splitlines()
    print("==" + f + " n=" + str(len(lines)))
    for l in lines[-8:]:
        print("L|" + cl(l))
