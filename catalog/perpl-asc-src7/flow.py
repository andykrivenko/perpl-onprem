"""Продолжение функции env и определение IsInitialized."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
EP = os.path.join(SRC, "cmd", "agentsecrets", "commands", "env.go")
s = open(EP, encoding="utf-8", errors="replace").read().splitlines()
for i in range(202, 219):
    if i < len(s):
        print(str(i + 1) + ">" + s[i].strip().encode("ascii", "replace").decode("ascii")[:70])
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if not f.endswith(".go"):
            continue
        p = os.path.join(base, f)
        t = open(p, encoding="utf-8", errors="replace").read()
        if "func IsInitialized" in t:
            ls = t.splitlines()
            for i, ln in enumerate(ls, 1):
                if "func IsInitialized" in ln:
                    print("II " + f + ":" + str(i) + " " + ln.strip()[:60])
                    for j in range(i, min(i + 4, len(ls))):
                        print("  " + ls[j].strip()[:64])
