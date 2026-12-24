"""Чем заканчивается node-обёртка: запуск нативного бинарника."""
import os

p = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
for i in range(151, 222):
    s = ls[i].rstrip()
    if s.strip():
        print(str(i + 1).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:78])
