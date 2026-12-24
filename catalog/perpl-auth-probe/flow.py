import subprocess
from prefect import flow
B = chr(92)
NODE = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
ASI = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def once(label, inp):
    try:
        p = subprocess.run([NODE, ASI, "status"], input=inp, capture_output=True, timeout=20)
        out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
        low = out.lower()
        print(label + " rc=" + str(p.returncode) + " reauthmsg=" + str(("re-authoriz" in low) or ("needs to be re-authorized" in low)) + " len=" + str(len(out)))
        print(label + "_TXT " + san(out)[:220])
    except Exception as e:
        print(label + " ERR " + str(e)[:90])

@flow(name="perpl-auth-probe")
def perpl_auth_probe():
    once("A", ("y" + chr(10)).encode())
    once("B", ("y" + chr(10)).encode())
    once("C", b"")

if __name__ == "__main__":
    perpl_auth_probe()
