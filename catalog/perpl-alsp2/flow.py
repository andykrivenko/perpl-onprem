import io
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
p = "C:/Perpl_onprem/state/ops/as-login-service-profile.ps1"
ls = io.open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
print("N", len(ls))
for i, l in enumerate(ls[:60], 1):
    print(str(i) + "|" + clean(l.strip())[:110])
