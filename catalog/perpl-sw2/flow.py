"""Vault-лаунчер и окружение службы по именам."""
import os, subprocess

BS = chr(92)
Q = chr(34)
V = "C:" + BS + "Perpl_onprem" + BS + "state" + BS + "backup" + BS + "start-opencode.vault.cmd"
print("VAULT_EXISTS=" + str(os.path.exists(V)))
if os.path.exists(V):
    for i, ln in enumerate(open(V, encoding="utf-8", errors="replace").read().splitlines(), 1):
        s = ln.strip()
        if s:
            print("  V" + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:96])

ps = ["powershell", "-NoProfile", "-Command",
      "$p = Get-ItemProperty -Path " + Q + "HKLM:\SYSTEM\CurrentControlSet\Services\perpl-engine\Parameters" + Q + "; $p.AppEnvironmentExtra"]
r = subprocess.run(ps, capture_output=True)
txt = (r.stdout or b"").decode("cp866", "replace")
for ln in txt.splitlines():
    s = ln.strip().replace(chr(0), "")
    if not s:
        continue
    if "=" in s:
        k, v = s.split("=", 1)
        if k.upper() in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA"):
            print("  E " + k + "=" + v.encode("ascii", "replace").decode("ascii")[:60])
        else:
            print("  E " + k + "=<hidden>")
    else:
        print("  R " + s.encode("ascii", "replace").decode("ascii")[:60])