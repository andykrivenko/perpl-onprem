import os, re
root = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "releases" + chr(92) + "agentsecrets-cli"
keys = ["password-stdin", "--token", "AGENTSECRETS_TOKEN", "AGENTSECRETS_API_KEY", "no-input", "non-interactive", "stdin"]
hits = []
files = 0
for dp, dn, fn in os.walk(root):
    for f in fn:
        if not (f.endswith(".js") or f.endswith(".mjs") or f.endswith(".cjs") or f.endswith(".md")):
            continue
        p = os.path.join(dp, f)
        try:
            if os.path.getsize(p) > 4000000:
                continue
            t = open(p, "r", encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        files += 1
        for k in keys:
            for m in re.finditer(re.escape(k), t):
                seg = t[max(0, m.start()-70):m.start()+90].replace(chr(10), " ")
                hits.append(f + "|" + k + "|" + seg)
                break
print("FILES", files, "HITS", len(hits))
seen = set()
n = 0
for h in hits:
    key = h.split("|")[1]
    if key in seen:
        continue
    seen.add(key)
    s = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in h)
    print("HIT " + s[:220])
    n += 1
    if n >= 12:
        break
