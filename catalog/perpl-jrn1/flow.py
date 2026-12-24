import os, glob, datetime
ROOT = r"C:\Perpl_onprem"
now = datetime.datetime.now().timestamp()
cands = {}
for p in glob.glob(os.path.join(ROOT, "logs", "*.log")):
    b = os.path.basename(p)
    for key in ("bridge", "limit", "engine", "keychain", "postgres", "prefect", "worker", "ngrok", "as-api"):
        if key in b:
            cands.setdefault(key, []).append(p)
for key in sorted(cands):
    best = max(cands[key], key=lambda p: os.path.getmtime(p))
    age = int((now - os.path.getmtime(best)) / 60)
    print("J|%s age_min=%d file=%s" % (key, age, os.path.basename(best)[:44]))
print("MON")
for l in open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()[-1:]:
    print("H|" + "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:180])
