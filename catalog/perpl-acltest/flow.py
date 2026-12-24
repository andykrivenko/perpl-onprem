import subprocess, os
B = chr(92)
f = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred-probe.tmp"
open(f, "w").write("x")
cn = os.environ.get("COMPUTERNAME", "")
print("CN|" + cn)
cmd = 'icacls "' + f + '" /inheritance:r /grant:r "SYSTEM:(R,W)" "Administrators:(F)" "' + cn + B + 'perpl_eng:(R)"'
p = subprocess.run(cmd, shell=True, capture_output=True)
def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())
print("ACL rc=" + str(p.returncode) + " out=" + san(((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace"))[:200])
os.remove(f)
sc = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "operator-engine-switch.ps1"
st = os.stat(sc)
print("SW size=" + str(st.st_size))
t = open(sc, "r", encoding="utf-8", errors="replace").read()
lines = t.split(chr(10))
print("SW lines=" + str(len(lines)))
for i, l in enumerate(lines[:44]):
    print("L" + str(i + 1) + "|" + san(l)[:150])
