"""Где журнал движка."""
import os, time

PREFIX = "C:" + chr(92) + "Perpl_onprem" + chr(92)
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
cands = []
for root in ("C:" + chr(92) + "Perpl_onprem" + chr(92) + "state", PREFIX + "logs"):
    if not os.path.isdir(root):
        continue
    for base, dirs, fs in os.walk(root):
        for f in fs:
            if not f.lower().endswith((".log", ".jsonl", ".txt")):
                continue
            p = os.path.join(base, f)
            try:
                st = os.stat(p)
            except Exception:
                continue
            if "engine" in f.lower() or "opencode" in f.lower():
                cands.append((st.st_mtime, p, st.st_size))
cands.sort(reverse=True)
for m, p, sz in cands[:6]:
    short = p.replace(PREFIX, "")
    print("  " + short.encode("ascii", "replace").decode("ascii")[:58] + " sz=" + str(sz) + " age=" + str(int(time.time() - m)))
