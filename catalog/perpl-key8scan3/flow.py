import json
from prefect import flow

FILES = [
"C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md",
"C:/Perpl_onprem/docs/perpl-karta-rabot.md",
"C:/Perpl_onprem/docs/perpl-paket-admin-laptop2.md",
"C:/Perpl_onprem/docs/perpl-flow-appendix.md",
]

@flow
def perpl_key8scan3():
    for p in FILES:
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except Exception:
            print("ERR " + p)
            continue
        for i, ln in enumerate(lines, 1):
            low = ln.lower()
            if "erplexity" in low or "7.3" in low:
                print("H " + p.split("/")[-1] + ":" + str(i) + " " + json.dumps(ln.strip(), ensure_ascii=True)[:420])

if __name__ == "__main__":
    perpl_key8scan3()
