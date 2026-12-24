import time, os
from prefect import flow
B = chr(92)
H = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "session-heartbeat.txt"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-hbchk")
def perpl_hbchk():
    for l in open(H, "r").read().split(chr(10))[:4]:
        print("H|" + san(l)[:90])
    st = os.stat(H)
    print("MTIME " + time.strftime("%H:%M:%S", time.gmtime(st.st_mtime)) + "Z NOW " + time.strftime("%H:%M:%S", time.gmtime()) + "Z")

if __name__ == "__main__":
    perpl_hbchk()
