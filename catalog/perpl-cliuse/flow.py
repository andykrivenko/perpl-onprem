import os, re
root = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "releases" + chr(92) + "agentsecrets-cli"
out = []
for dp, dn, fn in os.walk(root):
    for f in fn:
        p = os.path.join(dp, f)
        try:
            if os.path.getsize(p) > 4000000:
                continue
            t = open(p, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "login" not in t:
            continue
        rel = p.replace(root, "")
        idx = t.find("Usage")
        seg = ""
        if idx >= 0:
            seg = t[idx:idx+400].replace(chr(10), " ")
        out.append(rel + "|" + str(len(t)) + "|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in seg)[:300])
print("MATCH", len(out))
for o in out[:6]:
    print("F|" + o)
