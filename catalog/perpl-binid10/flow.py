"""EnsureRegistered: как именно регистрируется бинарник."""
import os

p = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\pkg\keychainauth\recovery.go"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
print("LINES=" + str(len(ls)))
for i, ln in enumerate(ls, 1):
    s = ln.rstrip()
    if i <= 90:
        print(str(i).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:78])
