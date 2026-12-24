import json
from prefect import flow

SPECS = [
("plan664", "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", 664),
("plan698", "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", 698),
("plan784", "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", 784),
("karta43", "C:/Perpl_onprem/docs/perpl-karta-rabot.md", 43),
("admin63", "C:/Perpl_onprem/docs/perpl-paket-admin-laptop2.md", 63),
("admin73", "C:/Perpl_onprem/docs/perpl-paket-admin-laptop2.md", 73),
("appx74", "C:/Perpl_onprem/docs/perpl-flow-appendix.md", 74),
]

@flow
def perpl_key8r3():
    for tag, p, ln in SPECS:
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
            if ln <= len(lines):
                print("T " + tag + " " + json.dumps(lines[ln - 1], ensure_ascii=True))
            else:
                print("T " + tag + " MISSING")
        except Exception as e:
            print("T " + tag + " ERR")

if __name__ == "__main__":
    perpl_key8r3()
