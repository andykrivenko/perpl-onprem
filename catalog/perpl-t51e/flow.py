from prefect import flow

P = "C:/Perpl_onprem/bin/start-opencode.cmd"

@flow
def perpl_t51e():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        for i, ln in enumerate(f.read().splitlines()):
            print("L " + str(i + 1) + " " + ln.strip()[:70].encode("ascii", "replace").decode("ascii"))

if __name__ == "__main__":
    perpl_t51e()
