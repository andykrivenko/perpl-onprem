"""Как демон определяет бинарник: идентичность процесса при регистрации."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
KEY = "unregistered_binary_pending_approval"
found = None
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if not f.endswith(".go"):
            continue
        p = os.path.join(base, f)
        t = open(p, encoding="utf-8", errors="replace").read()
        if KEY in t:
            ls = t.splitlines()
            for i, ln in enumerate(ls, 1):
                if KEY in ln:
                    print("M " + f + ":" + str(i))
                    for j in range(max(0, i - 6), min(len(ls), i + 2)):
                        print("  " + ls[j].strip().encode("ascii", "replace").decode("ascii")[:88])
                    found = True
                    break
        if found:
            break
    if found:
        break
if not found:
    print("NOFIND")
