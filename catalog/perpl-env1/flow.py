import os, io
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
for k in ["USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "USERNAME"]:
    print("E", k, clean(os.environ.get(k, "?"))[:60])
p = "C:/Perpl_onprem/state/ops/engine-switch-vault.ps1"
ls = io.open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
print("N", len(ls))
for i, l in enumerate(ls[:45], 1):
    t = clean(l.strip())[:100]
    if t:
        print(str(i) + "|" + t)
