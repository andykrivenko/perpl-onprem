import os, base64
p = r"C:\Perpl_onprem\docs\perpl-plan-dovodki-laptop2.md"
lines = open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
idx = [i for i, l in enumerate(lines) if "матриц" in l.lower()]
blk = []
for i in idx[:3]:
    blk.extend(lines[max(0, i - 3):i + 8])
txt = "\n".join(blk)
print("B64=" + base64.b64encode(txt.encode("utf-8")).decode("ascii"))
