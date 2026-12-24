from prefect import flow
B = chr(92)
G = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "engine-switch-guard.cmd"

@flow(name="perpl-guardread")
def perpl_guardread():
    with open(G, "r", encoding="cp1251", errors="replace") as f:
        for i, l in enumerate(f, 1):
            t = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l.rstrip())[:170]
            if t:
                print("G" + str(i) + "|" + t)

if __name__ == "__main__":
    perpl_guardread()
