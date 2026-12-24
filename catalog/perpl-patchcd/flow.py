import hashlib
import shutil
import time
from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "bin" + B + "start-opencode.cmd"
OLD = ("cd /d C:" + B + "Perpl_onprem" + B + "state" + B + "engine-env").encode()
NEW = ("cd /d C:" + B + "Perpl_onprem").encode()

def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]

@flow(name="perpl-patchcd")
def perpl_patchcd():
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = P + ".bak-" + ts
    shutil.copy2(P, bak)
    print("BACKUP " + bak.split(B)[-1] + " sha=" + sha(bak) + " size=" + str(len(open(bak, "rb").read())))
    data = open(P, "rb").read()
    print("BEFORE sha=" + sha(P) + " size=" + str(len(data)) + " hits=" + str(data.count(OLD)))
    if data.count(OLD) != 1:
        print("ABORT hits not 1")
        return
    data = data.replace(OLD, NEW)
    with open(P, "wb") as f:
        f.write(data)
    after = open(P, "rb").read()
    print("AFTER sha=" + sha(P) + " size=" + str(len(after)) + " oldleft=" + str(after.count(OLD)) + " newhits=" + str(after.count(NEW)))
    txt = after.decode("cp1251", "replace")
    for i, l in enumerate(txt.splitlines()[:5], 1):
        print("L" + str(i) + " " + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])

if __name__ == "__main__":
    perpl_patchcd()
