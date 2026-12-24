"""Что в журнале движка после перезапуска."""
import os

BS = chr(92)
LOGP = "C:" + BS + "Perpl_onprem" + BS + "logs" + BS + "opencode.log"
ls = open(LOGP, encoding="utf-8", errors="replace").read().splitlines()
print("N=" + str(len(ls)))
for key in ("SEC-403", "Injecting", "No secrets found", "Re-authorizing", "listening", "error", "Error"):
    c = sum(1 for x in ls if key in x)
    print("  C " + key + "=" + str(c))
print("--- 62..72")
for i in range(61, min(72, len(ls))):
    print(str(i + 1).rjust(3) + " " + ls[i].strip().encode("ascii", "replace").decode("ascii")[:76])
