import os, glob
ROOT = r"C:\Perpl_onprem"
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]
kc = sorted(glob.glob(os.path.join(ROOT, "logs", "kca.*.log")), key=os.path.getmtime)
pg = sorted(glob.glob(os.path.join(ROOT, "logs", "*pg*")), key=os.path.getmtime)
for grp, nm in ((kc, "KCA"), (pg, "PG")):
    if not grp:
        print(nm + " none"); continue
    p = grp[-1]
    lines = [l for l in open(p, "r", errors="replace").read().strip().splitlines() if l.strip()]
    print("==%s %s n=%d" % (nm, os.path.basename(p)[:34], len(lines)))
    for l in lines[-3:]:
        print("L|" + cl(l))
