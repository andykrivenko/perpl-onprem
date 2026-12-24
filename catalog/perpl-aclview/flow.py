import subprocess, os
B = chr(92)
f = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"
open(f, "w").write("")
p = subprocess.run('icacls "' + f + '"', shell=True, capture_output=True)
def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())
print("ACLLIST=" + san(((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace"))[:400])
os.remove(f)
sc = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
t = open(sc, "r", encoding="utf-8", errors="replace").read()
lines = t.split(chr(10))
for i, l in enumerate(lines[44:145], start=45):
    print("L" + str(i) + "|" + san(l)[:160])
