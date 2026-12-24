import os
import time
from prefect import flow
B = chr(92)

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-opsfresh")
def perpl_opsfresh():
    now = time.time()
    roots = ["C:" + B + "Perpl_onprem" + B + "state" + B + "ops", "C:" + B + "Perpl_onprem" + B + "logs"]
    found = []
    for root in roots:
        try:
            for f in os.listdir(root):
                p = root + B + f
                try:
                    st = os.stat(p)
                except Exception:
                    continue
                age = (now - st.st_mtime) / 60.0
                if age < 25 and st.st_size > 0:
                    found.append((int(st.st_mtime), p, st.st_size, int(age)))
        except Exception:
            pass
    found.sort()
    for mt, p, sz, age in found[-8:]:
        print("FRESH age=" + str(age) + "m size=" + str(sz) + " " + san(p)[:160])
    if not found:
        print("FRESH none")

if __name__ == "__main__":
    perpl_opsfresh()
