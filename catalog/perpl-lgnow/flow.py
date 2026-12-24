import json
from prefect import flow

BASE = "C:/Perpl_onprem/state/params/baseline.json"

@flow
def perpl_lgnow():
    with open(BASE, "r", encoding="utf-8") as f:
        d = json.load(f)
    lg = d.get("limitguard", {})
    rt = d.get("retention", {})
    for k in ["requests_per_minute", "burst", "call_bytes", "concurrent", "mode", "listen_port", "upstream_port"]:
        print("LG " + k + " = " + json.dumps(lg.get(k), ensure_ascii=True))
    print("RT limitguard_journal_days = " + json.dumps(rt.get("limitguard_journal_days"), ensure_ascii=True))
    print("VER " + str(d.get("version")))

if __name__ == "__main__":
    perpl_lgnow()
