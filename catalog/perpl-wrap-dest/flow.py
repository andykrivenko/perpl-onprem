"""Куда обёртка кладёт нативный бинарник и чем его запускает."""
import os

p = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "releases" + chr(92) + "agentsecrets-cli" + chr(92) + "node_modules" + chr(92) + "@the-17" + chr(92) + "agentsecrets" + chr(92) + "bin" + chr(92) + "agentsecrets.js"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
print("##### 30-70")
for i in range(29, 70):
    s = ls[i].rstrip()
    if s.strip():
        print(str(i + 1).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:76])
print("##### 170-200")
for i in range(169, min(200, len(ls))):
    s = ls[i].rstrip()
    if s.strip():
        print(str(i + 1).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:76])
