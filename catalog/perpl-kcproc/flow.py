import subprocess
from prefect import flow

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-kcproc")
def perpl_kcproc():
    p = subprocess.run(["tasklist", "/FI", "imagename eq keychain-auth.exe", "/FO", "CSV", "/NH"], capture_output=True, timeout=25)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("TASKLIST " + san(o)[:400])

if __name__ == "__main__":
    perpl_kcproc()
