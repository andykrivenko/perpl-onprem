import subprocess
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-empty-pass")
def perpl_empty_pass():
    try:
        p = subprocess.run([EXE, "login", "--server", "http://127.0.0.1:8000/api"], input=("someone@example.com" + chr(10)).encode(), capture_output=True, timeout=25)
        out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
        low = out.lower()
        print("RC " + str(p.returncode))
        print("HAS_EMPTY_WARN " + str(("empty" in low) or ("required" in low) or ("cannot be" in low)))
        print("OUT " + san(out)[-320:])
    except Exception as e:
        print("ERR " + str(e)[:120])

if __name__ == "__main__":
    perpl_empty_pass()
