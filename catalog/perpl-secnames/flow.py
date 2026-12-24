import subprocess, os
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-secnames")
def perpl_secnames():
    p = subprocess.run([EXE, "secrets", "list"], capture_output=True, timeout=30)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    txt = san(o).replace(".", " ")
    names = []
    for w in txt.split():
        if w.isupper() and len(w) > 4 and (("_" in w) or ("KEY" in w) or ("TOKEN" in w) or ("URL" in w)):
            if w not in names:
                names.append(w)
    print("NAMES " + ",".join(names)[:300])
    envn = [n for n in os.environ.keys()]
    print("INPROC " + ",".join(sorted([n for n in names if n in envn]))[:200])
    print("NOTINPROC " + ",".join(sorted([n for n in names if n not in envn]))[:200])

if __name__ == "__main__":
    perpl_secnames()
