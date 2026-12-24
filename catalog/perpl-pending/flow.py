"""Очередь ожидающих подтверждения."""
import subprocess

BS = chr(92)
KC = "C:" + BS + "Perpl_onprem" + BS + "bin" + BS + "keychain-auth.exe"
for cmd in (["list-pending"], ["status"], ["identity"]):
    r = subprocess.run([KC] + cmd, capture_output=True)
    txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    print("### " + cmd[0] + " rc=" + str(r.returncode) + " len=" + str(len(txt)))
    for ln in [x for x in txt.splitlines() if x.strip()][:6]:
        print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:74])
