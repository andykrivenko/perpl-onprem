"""Что клиент делает при unregistered_binary и какие есть команды про доверие."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
KEYS = ("IsUnregistered", "pending_approval", "Register", "register", "approve", "Approve", "trust", "Trust")
for base, dirs, fs in os.walk(SRC):
    if ".git" in base:
        continue
    for f in fs:
        if not f.endswith(".go") or f.endswith("_test.go"):
            continue
        p = os.path.join(base, f)
        rel = p[len(SRC) + 1:]
        try:
            ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
        except Exception:
            continue
        for i, ln in enumerate(ls, 1):
            s = ln.strip()
            if s.startswith("//"):
                continue
            if any(k in s for k in ("IsUnregistered", "pending_approval", "RegisterBinary", "register_binary", "trust_binary")):
                print(rel + ":" + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:80])