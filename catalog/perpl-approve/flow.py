"""Подтверждение бинарника системного профиля."""
import subprocess

BS = chr(92)
KC = "C:" + BS + "Perpl_onprem" + BS + "bin" + BS + "keychain-auth.exe"
SYSBIN = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"
H = "sha256:b7c30cd275f4b68177f143ae09d519f113205c99b04635551fa4688381f7fd1c"

def run(args, tmo=40):
    try:
        r = subprocess.run([KC] + args, capture_output=True, timeout=tmo)
        return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return -9, "TIMEOUT"

rc, txt = run(["approve", H, SYSBIN])
print("APPROVE rc=" + str(rc) + " :: " + " ".join(txt.split())[:110].encode("ascii", "replace").decode("ascii"))
rc2, t2 = run(["list-pending"])
lines = [x.strip() for x in t2.splitlines() if x.strip()]
print("PENDING rc=" + str(rc2) + " :: " + (lines[0] if lines else "").encode("ascii", "replace").decode("ascii")[:80])
rc3, t3 = run(["authorize", SYSBIN, "AgentSecrets"])
print("AUTHZ rc=" + str(rc3) + " :: " + " ".join(t3.split())[:100].encode("ascii", "replace").decode("ascii"))
