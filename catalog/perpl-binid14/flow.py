"""Что клиент шлёт в рукопожатии и умеет ли node-CLI регистрацию."""
import os

GO = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\pkg\keychainauth\protocol.go"
ls = open(GO, encoding="utf-8", errors="replace").read().splitlines()
print("##### protocol.go")
for i, ln in enumerate(ls, 1):
    s = ln.strip()
    if ("binary" in s.lower() or "Client" in s) and not s.startswith("//"):
        print("  " + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:76])

JS = r"C:\Perpl_onprem\releases\agentsecrets-cli"
print("##### node cli")
n = 0
for base, dirs, fs in os.walk(JS):
    if "node_modules" not in base:
        continue
    for f in fs:
        if not f.endswith((".js", ".cjs", ".mjs")) or "agentsecrets" not in f.lower():
            continue
        p = os.path.join(base, f)
        try:
            t = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        for i, ln in enumerate(t.splitlines(), 1):
            s = ln.strip()
            if any(k in s for k in ("pending_approval", "unregistered", "authorize", "register")):
                print("  " + f + ":" + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:66])
                n += 1
                break
        if n > 6:
            break
    if n > 6:
        break
print("JSHITS=" + str(n))