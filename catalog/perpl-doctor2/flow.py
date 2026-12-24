import subprocess
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-doctor2")
def perpl_doctor2():
    p = subprocess.run([EXE, "doctor"], capture_output=True, timeout=40)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("DOCTOR " + san(o)[:1100])

if __name__ == "__main__":
    perpl_doctor2()
