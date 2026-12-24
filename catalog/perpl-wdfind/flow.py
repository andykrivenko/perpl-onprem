import os
from prefect import flow
B = chr(92)

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-wdfind")
def perpl_wdfind():
    for d in ["state" + B + "ops", "bin", "state"]:
        root = "C:" + B + "Perpl_onprem" + B + d
        try:
            for f in sorted(os.listdir(root)):
                if "watch" in f.lower():
                    p = root + B + f
                    print("HIT " + san(d + B + f)[:120] + " size=" + str(os.path.getsize(p)))
        except Exception as e:
            print("ERR " + san(d) + " " + type(e).__name__)

if __name__ == "__main__":
    perpl_wdfind()
