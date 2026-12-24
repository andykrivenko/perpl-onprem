import os
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
p = "C:/Users/pplx_svc/AppData/Local/keychain-auth/audit.log"
raw = open(p, "rb").read().decode("utf-8", "replace").splitlines()
print("LINES", len(raw))
ms = [l for l in raw if "b7c30cd" in l]
print("MATCH", len(ms))
for l in ms[-4:]:
    print("L|" + clean(l)[:200])
for l in raw[-3:]:
    print("T|" + clean(l)[:160])
