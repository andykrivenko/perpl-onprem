def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
paths = ["C:/Users/pplx_svc/AppData/Local/keychain-auth/audit.log", "C:/Windows/System32/config/systemprofile/AppData/Local/keychain-auth/audit.log"]
toks = ["pending", "denied", "await", "approv", "queued", "reject"]
for p in paths:
    raw = open(p, "rb").read().decode("utf-8", "replace").splitlines()
    print("F", p.split("/")[2][:12], "LINES", len(raw))
    for t in toks:
        c = sum(1 for l in raw if t in l.lower())
        print("  TOK", t, c)
    first = raw[0] if raw else ""
    print("  SAMPLE|" + clean(first)[:330])
