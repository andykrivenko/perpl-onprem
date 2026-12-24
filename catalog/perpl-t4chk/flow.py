import json
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
MS = ["SWITCH OK", "10:20:42", "AgentSecrets", "\u0441\u0442\u043e\u0440\u043e\u0436", "heartbeat", "\u0441\u0435\u0440\u0434\u0446\u0435\u0431\u0438\u0435\u043d", "G1", "lcwd", "\u043d\u043e\u0441\u0438\u0442\u0435\u043b", "\u043a\u0430\u0440\u0442\u0430 \u0440\u0430\u0431\u043e\u0442", "\u043c\u0430\u0442\u0440\u0438\u0446", "baseline", "\u0432\u0438\u0442\u0440\u0438\u043d", "enforce", "64", "ERR_STREAM_WRITE_AFTER_END", "MCP", "\u042d\u0442\u0430\u043f-\u043a\u0430\u043d\u0434\u0438\u0434\u0430\u0442", "\u0438\u043d\u0446\u0438\u0434\u0435\u043d\u0442", "\u0432\u0438\u0437\u0438\u0442"]

@flow
def perpl_t4chk():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    for m in MS:
        hits = [i + 1 for i, ln in enumerate(p) if m in ln]
        tag = str(len(hits)) + " " + ",".join(str(x) for x in hits[:4])
        print("M " + json.dumps(m, ensure_ascii=True) + " " + tag)

if __name__ == "__main__":
    perpl_t4chk()
