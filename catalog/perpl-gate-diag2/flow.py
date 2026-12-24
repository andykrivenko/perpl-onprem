import os, subprocess, time
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
S = "C:/Perpl_onprem/state/ops/engine-switch-vault.ps1"
print("SCRIPT=" + str(os.path.exists(S)))
if os.path.exists(S):
    t = open(S, encoding="utf-8", errors="replace").read()
    print("CHARS=" + str(len(t)))
    for i, ln in enumerate(t.splitlines(), 1):
        low = ln.lower()
        if ("nssm" in low) or ("appparameters" in low) or ("setenv" in low) or ("deepseek" in low):
            print("  " + str(i) + " " + ln.strip().encode("ascii", "replace").decode("ascii")[:150])
K = "C:/Perpl_onprem/bin/keychain-auth.exe"
print("KC=" + str(os.path.exists(K)))
if os.path.exists(K):
    try:
        r = subprocess.run([K, "list-pending"], capture_output=True, timeout=90)
        out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
        print("RC=" + str(r.returncode))
        print("PEND=" + (" ".join(out.split())).encode("ascii", "replace").decode("ascii")[:700])
    except Exception as e:
        print("PEND_ERR=" + str(e).encode("ascii", "replace").decode("ascii")[:200])
