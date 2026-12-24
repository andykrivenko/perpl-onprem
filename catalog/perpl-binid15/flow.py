"""Предрегистрация в node-CLI."""
import os, glob

pat = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
ls = open(pat, encoding="utf-8", errors="replace").read().splitlines()
print("LINES=" + str(len(ls)))
for i in range(139, 200):
    s = ls[i].rstrip()
    print(str(i + 1).rjust(3) + " " + s.encode("ascii", "replace").decode("ascii")[:78])
