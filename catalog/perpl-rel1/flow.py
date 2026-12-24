import os
base = "C:/Perpl_onprem/releases"
print("SUBS", sorted([d for d in os.listdir(base) if os.path.isdir(os.path.join(base, d))])[:15])
hits = []
for dp, dn, fn in os.walk(base):
    if dp.count(os.sep) - base.count(os.sep) > 2:
        dn[:] = []
        continue
    for f in fn:
        if f.lower().startswith("agentsecrets") or f.lower().startswith("keychain"):
            hits.append(os.path.join(dp, f).replace(base, "."))
for h in hits[:12]:
    print("H", h[:110])
print("TOTAL", len(hits))
