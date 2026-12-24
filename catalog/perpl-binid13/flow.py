"""Тело tryRegistrationRepair."""
import os

p = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\pkg\keychainauth\recovery.go"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
for i in range(82, 116):
    s = ls[i].rstrip()
    print(str(i + 1).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:80])
