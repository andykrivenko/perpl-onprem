import os
base = "C:/Perpl_onprem"
pat = "b7c30cd275f4b681"
found = []
for dp, dn, fn in os.walk(base):
    low = dp.lower()
    if "node_modules" in low or "releases" in low or ".git" in low or "pgsql-data" in low or "prefect-home" in low:
        continue
    for f in fn:
        p = os.path.join(dp, f)
        try:
            if os.path.getsize(p) > 3000000:
                continue
            d = open(p, "rb").read()
        except Exception:
            continue
        if pat.encode() in d:
            found.append(p.replace(base, "."))
for f in found[:15]:
    print("H", f[:110])
print("TOTAL", len(found))
dirs = []
for dp, dn, fn in os.walk(base):
    low = dp.lower()
    if "node_modules" in low or "pgsql-data" in low:
        continue
    for d in dn:
        if "secret" in d.lower() or "approv" in d.lower():
            dirs.append(os.path.join(dp, d).replace(base, "."))
for d in dirs[:15]:
    print("D", d[:110])
