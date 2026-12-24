"""Что делает recoverRegister."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if not f.endswith(".go") or f.endswith("_test.go"):
            continue
        p = os.path.join(base, f)
        rel = p[len(SRC) + 1:]
        ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
        for i, ln in enumerate(ls, 1):
            s = ln.strip()
            if "recoverRegister" in s or "RegisterCurrentBinary" in s or "EnsureRegistered" in s:
                print(rel + ":" + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:80])
