"""Файлы переключения движка."""
import os

BS = chr(92)
for d in ("C:" + BS + "Perpl_onprem" + BS + "state" + BS + "ops", "C:" + BS + "Perpl_onprem" + BS + "bin", "C:" + BS + "Perpl_onprem" + BS + "tools"):
    if not os.path.isdir(d):
        continue
    for f in sorted(os.listdir(d)):
        low = f.lower()
        if "engine" in low or "switch" in low or "start-opencode" in low:
            p = os.path.join(d, f)
            print(f.encode("ascii", "replace").decode("ascii") + " sz=" + str(os.path.getsize(p)) + " dir=" + d.split(BS)[-1])
