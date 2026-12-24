import os
ROOT = r"C:\Perpl_onprem"
for l in open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()[-3:]:
    print("H|" + "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:180])
