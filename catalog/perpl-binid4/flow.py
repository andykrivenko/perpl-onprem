"""Идентичность бинарника: файлы пакета и контекст os.Executable."""
import os

PKG = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main\pkg\keychainauth"
print("FILES=" + ",".join(sorted(x for x in os.listdir(PKG) if x.endswith(".go"))))
for name in ("peer_verify_other.go", "peer_verify_windows.go", "errors.go"):
    p = os.path.join(PKG, name)
    if not os.path.exists(p):
        continue
    ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
    print("### " + name + " lines=" + str(len(ls)))
    for i, ln in enumerate(ls, 1):
        s = ln.strip()
        if any(k in s for k in ("os.Executable", "BinaryHash", "reasonUnregistered", "func ", "sha256", "filepath.Base", "Base(")):
            print("  " + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:86])
