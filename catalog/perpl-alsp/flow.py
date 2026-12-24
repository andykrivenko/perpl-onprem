import io, json
p = "C:/Perpl_onprem/state/ops/as-login-service-profile.ps1"
ls = io.open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
print("N", len(ls))
for i, l in enumerate(ls[:70], 1):
    print("J|" + json.dumps(str(i) + ":" + l[:220]))
