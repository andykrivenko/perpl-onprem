import os
import subprocess
from prefect import flow
B = chr(92)

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-panelfind")
def perpl_panelfind():
    hits = []
    for root, dirs, files in os.walk("C:" + B + "Perpl_onprem"):
        if root.count(B) > 5:
            dirs[:] = []
            continue
        for f in files:
            lf = f.lower()
            if "baseline" in lf and lf.endswith(".json"):
                p = root + B + f
                try:
                    hits.append(san(p) + " size=" + str(os.path.getsize(p)))
                except Exception:
                    pass
    for h in hits[:6]:
        print("BL " + h[:180])
    try:
        for d in sorted(os.listdir("C:" + B + "Perpl_onprem" + B + "catalog")):
            ld = d.lower()
            if "panel" in ld or "param" in ld or "invent" in ld:
                print("DIR " + san(d)[:120])
    except Exception as e:
        print("DIR ERR " + type(e).__name__)
    p = subprocess.run(["curl.exe", "-s", "-o", "NUL", "-w", "%{http_code}", "--max-time", "5", "http://127.0.0.1:4200/"], capture_output=True, timeout=20)
    print("UI4200 code=" + san((p.stdout or b"").decode("cp1251", "replace")).strip()[:10])

if __name__ == "__main__":
    perpl_panelfind()
