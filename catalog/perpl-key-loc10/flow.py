"""Поиск исполняемого файла node на узле и путь запуска службы ограничителя."""
import os
import subprocess

ROOT = r"C:\Perpl_onprem"


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


found = []
for base, dirs, files in os.walk(ROOT):
    depth = base[len(ROOT):].count(os.sep)
    if depth > 3:
        dirs[:] = []
        continue
    for f in files:
        if f.lower() in ("node.exe", "node"):
            found.append(os.path.join(base, f))
    if len(found) > 3:
        break
print("WALK=" + str(len(found)))
for f in found[:4]:
    print("  " + ac(f, 90))

for name in ("perpl-limit", "perpl-limit-mark"):
    p = subprocess.run(["sc", "qc", name], capture_output=True, timeout=60)
    out = p.stdout.decode("cp866", "replace")
    print("QC " + name + " rc=" + str(p.returncode))
    for ln in out.splitlines():
        if "BINARY_PATH_NAME" in ln:
            print("  " + ac(ln, 120))
    if p.returncode != 0:
        print("  E " + ac(out + p.stderr.decode("cp866", "replace"), 70))
