"""Где упоминается STAGING в сценариях."""
import os

BS = chr(92)
hits = 0
for root in ("C:" + BS + "Perpl_onprem" + BS + "bin", "C:" + BS + "Perpl_onprem" + BS + "tools", "C:" + BS + "Perpl_onprem" + BS + "state" + BS + "engine-env"):
    if not os.path.isdir(root):
        continue
    for base, dirs, fs in os.walk(root):
        for f in fs:
            if not f.lower().endswith((".cmd", ".ps1", ".bat", ".json", ".env", ".txt")):
                continue
            p = os.path.join(base, f)
            try:
                t = open(p, encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            if "STAGING" in t or "staging" in t:
                for i, ln in enumerate(t.splitlines(), 1):
                    if "STAGING" in ln or "staging" in ln:
                        print(f.encode("ascii", "replace").decode("ascii")[:26] + ":" + str(i) + " " + ln.strip().encode("ascii", "replace").decode("ascii")[:64])
                        hits += 1
                        break
            if hits > 8:
                break
    if hits > 8:
        break
print("HITS=" + str(hits))
