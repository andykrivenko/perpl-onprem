"""Кто и как вычисляет идентичность бинарника клиента."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
KEYS = ("reasonUnregisteredBinary", "os.Executable", "BinaryHash", "binaryHash", "BinaryName", "BinaryID")
hits = {}
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if not f.endswith(".go") or f.endswith("_test.go"):
            continue
        p = os.path.join(base, f)
        try:
            t = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for k in KEYS:
            if k in t:
                hits.setdefault(k, []).append(p[len(SRC) + 1:])
for k in KEYS:
    v = hits.get(k, [])
    print("== " + k + " n=" + str(len(v)))
    for x in v[:5]:
        print("   " + x.encode("ascii", "replace").decode("ascii")[:70])
