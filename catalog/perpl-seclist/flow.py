import subprocess
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-seclist")
def perpl_seclist():
    p = subprocess.run([EXE, "secrets", "list"], capture_output=True, timeout=30)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("LIST rc=" + str(p.returncode) + " " + san(o)[:500])
    p2 = subprocess.run([EXE, "project", "list"], capture_output=True, timeout=30)
    o2 = ((p2.stdout or b"") + (p2.stderr or b"")).decode("cp1251", "replace")
    print("PROJ rc=" + str(p2.returncode) + " " + san(o2)[:500])

if __name__ == "__main__":
    perpl_seclist()
