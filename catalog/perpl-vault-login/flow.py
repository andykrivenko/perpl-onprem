
import subprocess, os, time
from prefect import flow
B = chr(92)
NODE = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
ASI = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
CF = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"
TK = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "token.json"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def call(args, inp, tmo):
    try:
        p = subprocess.run([NODE, ASI] + args, input=inp, capture_output=True, timeout=tmo)
        out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
        return p.returncode, out
    except Exception as e:
        return -9, "ERR " + str(e)

def wipe():
    try:
        with open(CF, "r+b") as fh:
            n = len(fh.read())
            fh.seek(0)
            fh.write(b"0" * n)
            fh.flush()
    except Exception:
        pass
    try:
        os.remove(CF)
    except Exception:
        pass
    return not os.path.exists(CF)

@flow(name="perpl-vault-login")
def perpl_vault_login():
    if not os.path.exists(CF):
        print("RESULT no-file")
        return "no-file"
    data = open(CF, "rb").read()
    lines = [x for x in data.decode("utf-8", "replace").replace(chr(13), "").split(chr(10)) if x]
    print("CRED lines=" + str(len(lines)) + " size=" + str(len(data)))
    if len(lines) < 2:
        print("RESULT bad-file")
        return "bad-file"
    two = (lines[0] + chr(10) + lines[1] + chr(10)).encode("utf-8")
    three = ("y" + chr(10)).encode("utf-8") + two
    rc, out = call(["login"], two, 22)
    low = out.lower()
    print("TRY1 rc=" + str(rc) + " failed=" + str("login failed" in low) + " reauth=" + str(("re-authoriz" in low) or ("needs to be re-authorized" in low)))
    if rc != 0 or "login failed" in low:
        rc2, out2 = call(["login"], three, 22)
        low2 = out2.lower()
        print("TRY2 rc=" + str(rc2) + " failed=" + str("login failed" in low2))
        if rc2 == 0 and "login failed" not in low2:
            rc, out = rc2, out2
    ok = (rc == 0) and ("login failed" not in out.lower())
    print("OUT " + san(out)[-260:])
    if not ok:
        print("KEEPFILE yes")
        print("RESULT login-fail")
        return "login-fail"
    print("WIPE deleted=" + str(wipe()))
    src, sout = call(["status"], b"", 20)
    sl = sout.lower()
    print("STATUS loggedin_yes=" + str("logged in: yes" in sl) + " auth401=" + str("auth-401" in sl))
    if os.path.exists(TK):
        st = os.stat(TK)
        print("TOKENJSON size=" + str(st.st_size) + " mtime=" + time.strftime("%H:%M:%S", time.gmtime(st.st_mtime)) + "Z")
    print("RESULT login-ok")
    return "login-ok"

if __name__ == "__main__":
    perpl_vault_login()
