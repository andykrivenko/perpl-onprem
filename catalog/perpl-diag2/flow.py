import os
from prefect import flow
B = chr(92)
CF = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"
LG = "C:" + B + "Perpl_onprem" + B + "logs" + B + "as-login.log"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-diag2")
def perpl_diag2():
    if os.path.exists(CF):
        data = open(CF, "rb").read()
        print("RAW size=" + str(len(data)) + " crlf=" + str(data.count(bytes([13]) + bytes([10]))) + " lf=" + str(data.count(bytes([10]))))
        lines = [x for x in data.decode("utf-8", "replace").replace(chr(13), "").split(chr(10)) if x]
        e = lines[0]
        p = lines[1] if len(lines) > 1 else ""
        dom = e.split("@")[1] if "@" in e else "NOAT"
        print("MAIL len=" + str(len(e)) + " has_space=" + str(" " in e) + " domain=" + san(dom)[:40] + " has_plus=" + str("+" in e))
        print("PASS len=" + str(len(p)) + " has_space=" + str(" " in p) + " lead_space=" + str(p[:1] == " ") + " tail_space=" + str(p[-1:] == " "))
    else:
        print("NOFILE")
    if os.path.exists(LG):
        t = open(LG, "r", encoding="utf-8", errors="replace").read().split(chr(10))
        tail = [x for x in t if x.strip()][-12:]
        for l in tail:
            print("LOG|" + san(l)[:120])
    else:
        print("NOLOG")

if __name__ == "__main__":
    perpl_diag2()