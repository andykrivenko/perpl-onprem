"""Тело функции ensureKeychainAuthForEnv построчно."""
import os

p = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\env.go"
s = open(p, encoding="utf-8", errors="replace").read().splitlines()
for i in range(193, 216):
    if i < len(s):
        print(str(i + 1) + ">" + s[i].strip().encode("ascii", "replace").decode("ascii")[:74])
