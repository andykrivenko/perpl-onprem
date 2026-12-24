"""Проверка синтаксиса нового ограничителя найденным node и сверка версии."""
import os
import subprocess

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
MARK = r"C:\Perpl_onprem\tools\mcp-limit-mark.js"
LIVE = r"C:\Perpl_onprem\tools\mcp-limit.js"


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


for lbl, f in (("MARK", MARK), ("LIVE", LIVE)):
    if os.path.exists(f):
        p = subprocess.run([NODE, "--check", f], capture_output=True, timeout=120)
        e = p.stderr.decode("utf-8", "replace") + p.stdout.decode("utf-8", "replace")
        print("CHK " + lbl + " rc=" + str(p.returncode) + " " + ac(e, 110))
    else:
        print("CHK " + lbl + " MISSING")

p = subprocess.run([NODE, "--version"], capture_output=True, timeout=60)
print("VER " + ac(p.stdout.decode("utf-8", "replace"), 20))
