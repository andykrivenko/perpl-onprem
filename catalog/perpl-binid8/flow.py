"""Точный текст подсказки при отказе по бинарнику."""
import os

p = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\cmd\agentsecrets\commands\root.go"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
for i in range(275, 306):
    s = ls[i].rstrip()
    print(str(i + 1).rjust(4) + " " + s.encode("ascii", "replace").decode("ascii")[:80])
