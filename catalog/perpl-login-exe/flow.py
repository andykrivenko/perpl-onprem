import subprocess, os
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"
CF = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-login-exe")
def perpl_login_exe():
    if not os.path.exists(CF):
        print("RESULT no-file")
        return "no-file"
    data = open(CF, "rb").read().decode("utf-8", "replace")
    lines = [x for x in data.replace(chr(13), "").split(chr(10)) if x]
    if len(lines) < 2:
        print("RESULT bad-file")
        return "bad-file"
    payload = (lines[0] + chr(10) + lines[1]).encode("utf-8")
    try:
        p = subprocess.run([EXE, "login", "--server", "http://127.0.0.1:8000/api"], input=payload, capture_output=True, timeout=25)
        out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
        rc = p.returncode
    except Exception as e:
        rc = -9
        out = "ERR " + str(e)
    low = out.lower()
    print("EXE rc=" + str(rc) + " failed=" + str("login failed" in low) + " len=" + str(len(out)))
    print("OUT " + san(out)[-240:])
    print("RESULT " + ("login-ok" if (rc == 0 and "login failed" not in low) else "login-fail"))

if __name__ == "__main__":
    perpl_login_exe()
