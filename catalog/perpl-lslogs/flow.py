import os, time
from prefect import flow
B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "logs"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-lslogs")
def perpl_lslogs():
    rows = []
    for f in os.listdir(D):
        p = os.path.join(D, f)
        try:
            st = os.stat(p)
            rows.append((st.st_mtime, f, st.st_size))
        except Exception:
            pass
    rows.sort(reverse=True)
    print("COUNT " + str(len(rows)))
    for m, f, s in rows[:18]:
        print("F|" + san(f)[:40] + "|" + str(s) + "|" + time.strftime("%m-%d %H:%M:%S", time.gmtime(m)))

if __name__ == "__main__":
    perpl_lslogs()
