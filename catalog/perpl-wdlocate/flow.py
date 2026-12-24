import subprocess
import os
from prefect import flow
B = chr(92)

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def go(cmd, t=25):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=t)
        return ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    except Exception as e:
        return "ERR " + type(e).__name__

@flow(name="perpl-wdlocate")
def perpl_wdlocate():
    t = go(["sc", "query", "state=", "all"])
    names = []
    for ln in t.splitlines():
        s = ln.strip()
        if s.upper().startswith("SERVICE_NAME:"):
            nm = s.split(":", 1)[1].strip()
            low = nm.lower()
            if "watch" in low or "engine" in low or "limit" in low:
                names.append(nm)
    print("SERVICES " + san(" | ".join(names))[:400])
    hits = []
    for root, dirs, files in os.walk("C:" + B + "Perpl_onprem"):
        depth = root.count(B)
        if depth > 6:
            dirs[:] = []
            continue
        for f in files:
            lf = f.lower()
            if lf.endswith(".log") and ("watchdog" in lf or "watch" in lf):
                p = root + B + f
                try:
                    st = os.stat(p)
                    hits.append(p + " size=" + str(st.st_size) + " mtime=" + str(int(st.st_mtime)))
                except Exception:
                    hits.append(p)
    print("LOGS " + san(" | ".join(hits[:8]))[:500])

if __name__ == "__main__":
    perpl_wdlocate()
