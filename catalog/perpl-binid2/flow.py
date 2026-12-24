"""Где определяется причина отказа и как считается идентичность бинарника."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src"
KEYS = ("reasonUnregisteredBinary", "BinaryID(", "binaryID", "ComputeBinary")
print("DIRS=" + ",".join(sorted(os.listdir(SRC))[:8]))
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
                ls = t.splitlines()
                for i, ln in enumerate(ls, 1):
                    if k in ln:
                        print("K " + k + " " + f + ":" + str(i))
                        print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:88])
                        break
                break
