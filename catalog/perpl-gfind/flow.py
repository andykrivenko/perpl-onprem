import os, subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
for d in ["C:/Perpl_onprem/state/ops", "C:/Perpl_onprem/tools", "C:/Perpl_onprem/bin"]:
    ns = [n for n in sorted(os.listdir(d)) if "gate" in n.lower() or "switch" in n.lower()]
    print("D", d.split("/")[-1], len(ns))
    for n in ns[:8]:
        print("  N", n[:70])
exe = "C:/Users/pplx_svc/.agentsecrets/bin/agentsecrets.exe_3.4.0"
r = subprocess.run([exe, "env", "--help"], capture_output=True, timeout=25)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
print("ENVHELP RC", r.returncode, "N", len(out))
for l in out[:16]:
    print("O|" + clean(l.strip())[:95])
