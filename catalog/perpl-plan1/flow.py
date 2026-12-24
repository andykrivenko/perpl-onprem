import os, re
ROOT = r"C:\Perpl_onprem"
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:165]
p = os.path.join(ROOT, "docs", "perpl-plan-dovodki-laptop2.md")
src = open(p, "r", encoding="utf-8", errors="replace").read()
print("SIZE=%d" % len(src))
lines = src.splitlines()
hits = [i for i, l in enumerate(lines) if "матриц" in l.lower() or "критичн" in l.lower()]
print("HITS=%r" % hits[:8])
for i in hits[:2]:
    for j in range(max(0, i - 2), min(len(lines), i + 14)):
        print("%d|%s" % (j + 1, cl(lines[j])))
