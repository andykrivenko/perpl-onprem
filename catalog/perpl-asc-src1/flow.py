"""Как CLI хранилища выбирает профиль и поднимает ли демона: разбор исходников Go."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
KW = ("spawn", "StartProcess", "ensureDaemon", "USERPROFILE", "pipe/keychain", "keychain-auth",
      "os.Getenv(\"HOME\")", "UserHomeDir")
files = []
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if f.endswith(".go"):
            files.append(os.path.join(base, f))
print("GOFILES=" + str(len(files)))
hits = {}
for p in files:
    try:
        s = open(p, encoding="utf-8", errors="replace").read()
    except Exception:
        continue
    n = sum(s.count(k) for k in KW)
    if n:
        hits[p] = (n, s)
top = sorted(hits.items(), key=lambda x: -x[1][0])[:3]
for p, (n, s) in top:
    print("F " + os.path.basename(p) + " n=" + str(n))
for p, (n, s) in top[:1]:
    shown = 0
    for i, ln in enumerate(s.splitlines(), 1):
        if any(k in ln for k in KW) and shown < 7:
            t = ln.strip().encode("ascii", "replace").decode("ascii")
            print(str(i) + ">" + t[:104])
            shown += 1
