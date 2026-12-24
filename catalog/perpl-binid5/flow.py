"""Как демон определяет бинарник клиента на Windows."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
KEYS = ("GetNamedPipeClientProcessId", "QueryFullProcessImageName", "PeerBinary", "peerBinary", "expectedPath", "ImagePath", "ProcessImage")
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if not f.endswith(".go"):
            continue
        p = os.path.join(base, f)
        rel = p[len(SRC) + 1:]
        try:
            ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
        except Exception:
            continue
        for i, ln in enumerate(ls, 1):
            s = ln.strip()
            if any(k in s for k in KEYS) and not s.startswith("//"):
                print(rel + ":" + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:82])
