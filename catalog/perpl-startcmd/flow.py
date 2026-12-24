"""Живой сценарий запуска движка."""
import os

BS = chr(92)
D = "C:" + BS + "Perpl_onprem" + BS + "bin"
names = sorted(x for x in os.listdir(D) if x.lower().startswith("start-opencode"))
for n in names:
    print("F " + n.encode("ascii", "replace").decode("ascii") + " sz=" + str(os.path.getsize(os.path.join(D, n))))
p = os.path.join(D, "start-opencode.cmd")
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
print("--- start-opencode.cmd n=" + str(len(ls)))
for i, ln in enumerate(ls, 1):
    s = ln.strip()
    if s and not s.lower().startswith("rem"):
        print(str(i).rjust(2) + " " + s.encode("ascii", "replace").decode("ascii")[:74])
