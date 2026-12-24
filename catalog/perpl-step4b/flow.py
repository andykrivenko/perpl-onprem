"""Имена секретов в подставленном окружении и окружение профиля."""
import json, os, subprocess

BS = chr(92)
SYSBIN = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"
CFG = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "config.json"

r = subprocess.run([SYSBIN, "env", "--", "cmd", "/c", "set"], capture_output=True, timeout=70)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
names = []
for ln in out.splitlines():
    if "=" not in ln:
        continue
    n = ln.split("=", 1)[0].strip()
    if len(n) > 3 and n.upper() == n and "_" in n:
        names.append(n)
print("SET rc=" + str(r.returncode) + " n=" + str(len(names)))
print("  N " + ",".join(names).encode("ascii", "replace").decode("ascii")[:160])
has = "DEEPSEEK_API_KEY" in names
print("DEEPSEEK_IN_SET=" + str(has))

if os.path.exists(CFG):
    try:
        d = json.load(open(CFG, encoding="utf-8"))
        keys = [k for k in d.keys() if "env" in k.lower() or "url" in k.lower()]
        for k in keys:
            print("  C " + k + "=" + str(d[k]).encode("ascii", "replace").decode("ascii")[:60])
    except Exception as e:
        print("CFG_ERR " + str(e)[:40])
