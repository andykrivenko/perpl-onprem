import subprocess
from prefect import flow
B = chr(92)

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def go(cmd, t=20):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=t)
        return san(((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace"))
    except Exception as e:
        return "ERR " + type(e).__name__

@flow(name="perpl-prebases")
def perpl_prebases():
    print("ENG " + go(["sc", "query", "perpl-engine"])[:400])
    p = subprocess.run(["tasklist", "/FI", "IMAGENAME eq node.exe", "/FO", "CSV"], capture_output=True, timeout=20)
    t = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("NODE lines=" + str(len(t.splitlines())) + " " + san(t)[:200])

if __name__ == "__main__":
    perpl_prebases()
