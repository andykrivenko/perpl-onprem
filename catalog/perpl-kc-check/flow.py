"""Проверка регистрации и прав бинарника."""
import subprocess

KC = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "bin" + chr(92) + "keychain-auth.exe"
TARGET = "C:" + chr(92) + "Users" + chr(92) + "pplx_svc" + chr(92) + ".agentsecrets" + chr(92) + "bin" + chr(92) + "agentsecrets.exe_3.4.0"
for svc in ("secrets", "agentsecrets"):
    r = subprocess.run([KC, "check", TARGET, svc], capture_output=True)
    txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    print("SVC=" + svc + " rc=" + str(r.returncode))
    for ln in txt.splitlines()[:5]:
        if ln.strip():
            print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:74])