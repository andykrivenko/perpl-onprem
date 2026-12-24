import os
base = "C:/Perpl_onprem"
hits = []
for dp, dn, fn in os.walk(base):
    low = dp.lower()
    if "node_modules" in low or "releases" in low or ".git" in low or "pgsql-data" in low:
        continue
    for f in fn:
        fl = f.lower()
        if any(k in fl for k in ["approv", "queue", "pending", "binary"]):
            p = os.path.join(dp, f)
            try:
                sz = os.path.getsize(p)
            except Exception:
                sz = -1
            hits.append((p.replace(base, "."), sz))
for h in hits[:25]:
    print("F", h[0][:110], h[1])
print("TOTAL", len(hits))
