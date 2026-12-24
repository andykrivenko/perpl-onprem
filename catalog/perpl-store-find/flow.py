"""Свежие записи доверия и имя пространства имён клиента."""
import os, time

BS = chr(92)
now = time.time()
roots = ["C:" + BS + "ProgramData", "C:" + BS + "Users" + BS + "pplx_svc" + BS + ".agentsecrets",
         "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets"]
print("##### fresh stores")
for root in roots:
    if not os.path.isdir(root):
        continue
    for base, dirs, fs in os.walk(root):
        if base.count(BS) - root.count(BS) > 3:
            dirs[:] = []
            continue
        for f in fs:
            low = f.lower()
            if not (low.endswith((".db", ".json", ".policy", ".store")) or "polic" in low or "trust" in low or "regist" in low):
                continue
            p = os.path.join(base, f)
            try:
                st = os.stat(p)
            except Exception:
                continue
            age = int(now - st.st_mtime)
            if age < 2700:
                print("  " + p.encode("ascii", "replace").decode("ascii")[-64:] + " age=" + str(age) + " sz=" + str(st.st_size))
print("##### namespace const")
SRC = "C:" + BS + "Perpl_onprem" + BS + "releases" + BS + "as-src" + BS + "agentsecrets-main" + BS + "pkg" + BS + "keychainauth"
for f in ("client.go", "protocol.go"):
    p = os.path.join(SRC, f)
    if not os.path.exists(p):
        continue
    for i, ln in enumerate(open(p, encoding="utf-8", errors="replace").read().splitlines(), 1):
        s = ln.strip()
        if s.startswith("const") or ("=" + " " + chr(34)) in s and ("secret" in s.lower() or "keychain" in s.lower() or "Service" in s):
            print("  " + f + ":" + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:66])
