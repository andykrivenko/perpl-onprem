"""Поиск env.go и чтение участка с ensureKeychainAuthForEnv."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
p = None
for base, dirs, fs in os.walk(SRC):
    if "env.go" in fs:
        p = os.path.join(base, "env.go")
        break
print("PATH=" + (p.encode("ascii", "replace").decode("ascii") if p else "NONE"))
if p:
    s = open(p, encoding="utf-8", errors="replace").read().splitlines()
    for i in range(193, 213):
        if i < len(s):
            print(str(i + 1) + ">" + s[i].strip().encode("ascii", "replace").decode("ascii")[:72])
