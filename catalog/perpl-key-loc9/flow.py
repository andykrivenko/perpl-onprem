"""Поиск node на узле, проверка синтаксиса нового ограничителя, снимок счётчиков и состояние службы."""
import json
import os
import shutil
import subprocess

ROOT = r"C:\Perpl_onprem"
MARK = os.path.join(ROOT, "tools", "mcp-limit-mark.js")
ST = os.path.join(ROOT, "state", "limit-state.json")

cands = [shutil.which("node")]
for p in (r"C:\Perpl_onprem\releases\node\node.exe",
          r"C:\Program Files\nodejs\node.exe",
          r"C:\Program Files (x86)\nodejs\node.exe",
          r"C:\Users\pplx_svc\AppData\Roaming\nvm\node.exe"):
    cands.append(p)


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


node = None
for c in cands:
    if c and os.path.exists(c):
        node = c
        print("NODE " + ac(c, 60))
        break
if not node:
    print("NODE NONE " + " ".join("1" if (c and os.path.exists(c)) else "0" for c in cands[1:]))
else:
    p = subprocess.run([node, "--check", MARK], capture_output=True, timeout=120)
    print("CHK rc=" + str(p.returncode) + " " + ac(p.stderr.decode("cp866", "replace") + p.stdout.decode("cp866", "replace"), 90))

try:
    d = json.load(open(ST, encoding="utf-8", errors="replace"))
    print("STTS=" + str(d.get("ts"))[:30])
    s = d.get("sessions")
    print("STSESS=" + (str(len(s)) if hasattr(s, "__len__") else str(s)))
except Exception as ex:
    print("ST EX " + ac(str(ex), 60))

p = subprocess.run(["sc", "query", "perpl-limit"], capture_output=True, timeout=60)
out = p.stdout.decode("cp866", "replace")
for ln in out.splitlines():
    if "STATE" in ln or "SERVICE_NAME" in ln:
        print("SVC " + ac(ln, 70))
