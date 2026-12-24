import json
from prefect import flow

CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"
KARTA = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"
PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
NL = chr(10)

ENTRIES = [
    ("## [perpl-plan-dovodki-laptop2 1.3.1] - 2026-12-24", "- perpl-plan-dovodki-laptop2.md: \u043a\u043b\u044e\u0447 Perplexity \u0443\u0431\u0440\u0430\u043d \u0438\u0437 \u0441\u043f\u0438\u0441\u043a\u0430 \u0432\u043d\u0435\u0448\u043d\u0438\u0445 \u043a\u043b\u044e\u0447\u0435\u0439 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430: \u044d\u0442\u0430\u043f 7.3 \u043f\u043e\u0434\u043a\u043b\u044e\u0447\u0430\u0435\u0442 Perplexity \u0447\u0435\u0440\u0435\u0437 MCP-\u043a\u043e\u043d\u043d\u0435\u043a\u0442\u043e\u0440, \u0432\u0445\u043e\u0434 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430 \u043e\u0434\u0438\u043d \u0440\u0430\u0437 \u0432 \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435 \u043d\u0430 \u0443\u0437\u043b\u0435 \u043f\u043e OAuth 2.1 \u0441 PKCE, \u043a\u043b\u044e\u0447 API \u044d\u0442\u0438\u043c \u0441\u0435\u0440\u0432\u0435\u0440\u043e\u043c \u043e\u0442\u043a\u043b\u043e\u043d\u044f\u0435\u0442\u0441\u044f. \u0418\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u044b \u0441\u0442\u0440\u043e\u043a\u0430 \u0434\u043e\u043b\u0433\u0430 \u043f.8 \u0438 \u0442\u0430\u0431\u043b\u0438\u0446\u0430 \u0434\u0435\u0439\u0441\u0442\u0432\u0438\u0439 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430."),
    ("## [perpl-paket-admin-laptop2 1.0.1] - 2026-12-24", "- perpl-paket-admin-laptop2.md: \u043a\u043b\u044e\u0447 Perplexity \u0434\u043b\u044f \u0432\u0442\u043e\u0440\u043e\u0433\u043e \u043f\u043b\u0430\u0433\u0438\u043d\u0430 \u043d\u0435 \u0442\u0440\u0435\u0431\u0443\u0435\u0442\u0441\u044f, \u044d\u0442\u0430\u043f 7.3 \u0438\u0441\u043f\u043e\u043b\u044c\u0437\u0443\u0435\u0442 \u0432\u0445\u043e\u0434 \u0432\u043b\u0430\u0434\u0435\u043b\u044c\u0446\u0430 \u0447\u0435\u0440\u0435\u0437 MCP-\u043a\u043e\u043d\u043d\u0435\u043a\u0442\u043e\u0440 \u0432 \u0431\u0440\u0430\u0443\u0437\u0435\u0440\u0435 \u043d\u0430 \u0443\u0437\u043b\u0435."),
]

@flow
def perpl_key8chg():
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    idx = len(cl)
    for i, ln in enumerate(cl):
        if ln.startswith("## ["):
            idx = i
            break
    block = []
    for head, body in ENTRIES:
        block.append(head)
        block.append("")
        block.append(body)
        block.append("")
    cl = cl[:idx] + block + cl[idx:]
    with open(CHG, "w", encoding="utf-8", newline="") as f:
        f.write(NL.join(cl) + NL)
    print("CHG ok lines=" + str(len(cl)) + " at=" + str(idx))
    for i in range(idx, min(idx + 9, len(cl))):
        print("CHGV " + json.dumps(cl[i], ensure_ascii=True))
    with open(KARTA, "r", encoding="utf-8") as f:
        k = f.read().splitlines()
    print("KARTAN " + str(len(k)))
    for i in range(0, min(60, len(k))):
        print("KAR " + str(i + 1) + " " + json.dumps(k[i][:150], ensure_ascii=True))
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    cnt = 0
    for i, ln in enumerate(p):
        if "7.1" in ln and cnt < 12:
            print("P71 " + str(i + 1) + " " + json.dumps(ln[:150], ensure_ascii=True))
            cnt += 1
    cnt = 0
    for i, ln in enumerate(p):
        if "\u0417\u0430\u0434\u0430\u0447\u0430 4" in ln and cnt < 8:
            print("PT4 " + str(i + 1) + " " + json.dumps(ln[:150], ensure_ascii=True))
            cnt += 1

if __name__ == "__main__":
    perpl_key8chg()
