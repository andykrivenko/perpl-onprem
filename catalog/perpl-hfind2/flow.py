import os
base = "C:/Perpl_onprem"
for sub in ["tools", "bin"]:
    p = os.path.join(base, sub)
    if os.path.isdir(p):
        ns = sorted(os.listdir(p))
        sel = [n for n in ns if ("secret" in n.lower() or "as-" in n.lower() or "approv" in n.lower() or "vault" in n.lower())]
        print("DIR", sub, "all=" + str(len(ns)), "sel=" + str(len(sel)))
        for n in sel[:14]:
            print("N", sub + "/" + n[:80])
pat = "b7c30cd275f4b681"
ops = os.path.join(base, "state", "ops")
n = 0
for f in sorted(os.listdir(ops)):
    p = os.path.join(ops, f)
    if not os.path.isfile(p) or os.path.getsize(p) > 2000000:
        continue
    try:
        d = open(p, "rb").read()
    except Exception:
        continue
    if pat.encode() in d:
        print("H", f[:80])
        n += 1
print("HITS", n)
