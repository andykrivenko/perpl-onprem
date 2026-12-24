import subprocess, os, time
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"
TK = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "token.json"
CFG = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "config.json"
LG = "C:" + B + "Perpl_onprem" + B + "logs" + B + "as-api.out.log"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-afterlogin")
def perpl_afterlogin():
    p = subprocess.run([EXE, "status"], capture_output=True, timeout=25)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("STATUS " + san(o)[:420])
    for f, nm in [(TK, "TOKEN"), (CFG, "CONFIG")]:
        if os.path.exists(f):
            st = os.stat(f)
            print(nm + " size=" + str(st.st_size) + " mtime=" + time.strftime("%m-%d %H:%M:%S", time.gmtime(st.st_mtime)) + "Z")
    sz = os.path.getsize(LG)
    with open(LG, "rb") as fh:
        fh.seek(max(0, sz - 40000))
        t = fh.read().decode("utf-8", "replace")
    rows = [x for x in t.split(chr(10)) if "login" in x.lower()]
    for l in rows[-6:]:
        print("A|" + san(l)[:170])

if __name__ == "__main__":
    perpl_afterlogin()
