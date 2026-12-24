import os, glob
ROOT = r"C:\Perpl_onprem"
names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "logs", "*")))
print("N=%d" % len(names))
print(",".join(names)[:900])
print("MON")
for l in open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()[-1:]:
    print("H|" + "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:180])
