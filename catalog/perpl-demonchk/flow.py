import subprocess
from prefect import flow

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def go(cmd, t=20):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=t)
        return san(((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace"))
    except Exception as e:
        return "ERR " + type(e).__name__

@flow(name="perpl-demonchk")
def perpl_demonchk():
    print("PROCS " + go(["tasklist", "/FI", "IMAGENAME eq keychain-auth.exe", "/FO", "LIST", "/V"])[:600])

if __name__ == "__main__":
    perpl_demonchk()
