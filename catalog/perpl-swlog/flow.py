from prefect import flow
B = chr(92)

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-swlog")
def perpl_swlog():
    for nm in ["operator-engine-switch.log", "engine-switch.log"]:
        p = "C:" + B + "Perpl_onprem" + B + "logs" + B + nm
        print("FILE " + nm)
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = [l.rstrip() for l in f if l.strip()]
            for l in lines[-10:]:
                print("L " + san(l)[:200])
        except Exception as e:
            print("ERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_swlog()
