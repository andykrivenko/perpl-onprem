import json
from prefect import flow

BASE = "C:/Perpl_onprem/state/params/baseline.json"

@flow
def perpl_srcsample():
    with open(BASE, "r", encoding="utf-8") as f:
        data = json.load(f)
    src = data.get("sources", {})
    print("SOURCES_COUNT " + str(len(src)))
    for k in sorted(src):
        if k.split(".")[0] in ("probe", "watchdog", "timeouts_seconds", "limitguard", "retention", "flow_retries", "schedules", "change_semantics"):
            print(k + " || " + json.dumps(src[k], ensure_ascii=True))

if __name__ == "__main__":
    perpl_srcsample()
