"""dest и запуск бинарника в обёртке."""
import os

p = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "releases" + chr(92) + "agentsecrets-cli" + chr(92) + "node_modules" + chr(92) + "@the-17" + chr(92) + "agentsecrets" + chr(92) + "bin" + chr(92) + "agentsecrets.js"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
for i, ln in enumerate(ls, 1):
    s = ln.strip()
    if any(k in s for k in ("dest", "binDir", "spawn", "execFile", "version", "agentsecrets.exe")):
        if s.startswith("//"):
            continue
        print(str(i).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:74])