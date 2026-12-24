import os
base = "C:/Perpl_onprem"
pat = "бинарн".encode("utf-8")
n = 0
for sub in ["docs", os.path.join("state", "ops")]:
    p = os.path.join(base, sub)
    if not os.path.isdir(p):
        continue
    for f in sorted(os.listdir(p)):
        fp = os.path.join(p, f)
        if not os.path.isfile(fp) or os.path.getsize(fp) > 5000000:
            continue
        try:
            d = open(fp, "rb").read()
        except Exception:
            continue
        if pat in d:
            print("H", sub + "/" + f[:70])
            n += 1
print("TOTAL", n)
