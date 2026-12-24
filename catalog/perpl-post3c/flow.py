"""Начало текущего журнала движка."""
import os

BS = chr(92)
LOGP = "C:" + BS + "Perpl_onprem" + BS + "logs" + BS + "opencode.log"
ls = open(LOGP, encoding="utf-8", errors="replace").read().splitlines()
print("N=" + str(len(ls)))
for i in range(0, 16):
    print(str(i + 1).rjust(3) + " " + ls[i].strip().encode("ascii", "replace").decode("ascii")[:74])