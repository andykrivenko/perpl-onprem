"""Состав профиля хранилища служебной учётки: только имена файлов и размеры."""
import os

ROOT = r"C:\Users\pplx_svc\.agentsecrets"
print("EX=" + str(os.path.exists(ROOT)))
if os.path.exists(ROOT):
    n = 0
    for base, dirs, fs in os.walk(ROOT):
        d = base[len(ROOT):].count(os.sep)
        if d > 2:
            dirs[:] = []
            continue
        rel = base[len(ROOT):] or "\\"
        print("D " + rel.encode("ascii", "replace").decode("ascii")[:60] + " f=" + str(len(fs)))
        for f in fs[:6]:
            try:
                sz = os.path.getsize(os.path.join(base, f))
            except Exception:
                sz = -1
            print("  " + f.encode("ascii", "replace").decode("ascii")[:44] + " " + str(sz))
            n += 1
            if n > 17:
                break
        if n > 17:
            break
