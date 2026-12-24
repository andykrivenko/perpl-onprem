import os
dirs = ["C:/Windows/System32/config/systemprofile/AppData/Local/keychain-auth", "C:/Users/pplx_svc/AppData/Local/keychain-auth"]
pat = "b7c30cd"
for d in dirs:
    print("DIR", d[:70], os.path.isdir(d))
    if not os.path.isdir(d):
        continue
    for f in sorted(os.listdir(d))[:12]:
        p = os.path.join(d, f)
        try:
            sz = os.path.getsize(p)
        except Exception:
            sz = -1
        print("  F", f[:50], sz)
        try:
            if os.path.isfile(p) and sz < 2000000:
                raw = open(p, "rb").read()
                if pat.encode() in raw:
                    print("  HIT", f[:40])
        except Exception:
            pass
