import os
p = r"C:\Perpl_onprem\docs\perpl-plan-dovodki-laptop2.md"
lines = open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
for j in range(724, 736):
    print("%d|%s" % (j + 1, lines[j][:220]))
