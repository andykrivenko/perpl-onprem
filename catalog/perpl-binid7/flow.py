"""Подсказки CLI при отказе по бинарнику."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
JOBS = [("cmd\\agentsecrets\\commands\\root.go", 262, 320),
        ("pkg\\errors\\errors.go", 40, 110)]
for rel, a, b in JOBS:
    p = os.path.join(SRC, rel)
    ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
    print("##### " + rel + " " + str(a) + "-" + str(b))
    for i in range(a - 1, min(b, len(ls))):
        s = ls[i].rstrip()
        print(str(i + 1).rjust(4) + " " + s.encode("ascii", "replace").decode("ascii")[:84])
