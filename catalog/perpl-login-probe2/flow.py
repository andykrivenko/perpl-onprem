import subprocess
from prefect import flow
B = chr(92)
NODE = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
ASI = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
KC = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "keychain-auth.exe"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-login-probe2")
def perpl_login_probe2():
    payload = ("y" + chr(10) + "probe.invalid@example.invalid" + chr(10) + "placeholder-not-real" + chr(10)).encode("utf-8")
    try:
        p = subprocess.run([NODE, ASI, "login"], input=payload, capture_output=True, timeout=25)
        out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
        print("TEST rc=" + str(p.returncode) + " len=" + str(len(out)))
        print("TAIL " + san(out)[-330:])
    except Exception as e:
        print("TEST ERR " + str(e)[:100])
    try:
        p2 = subprocess.run([KC, "--help"], capture_output=True, timeout=20)
        o2 = ((p2.stdout or b"") + (p2.stderr or b"")).decode("cp1251", "replace")
        print("KCHELP " + san(o2)[:600])
    except Exception as e:
        print("KCHELP ERR " + str(e)[:100])

if __name__ == "__main__":
    perpl_login_probe2()
