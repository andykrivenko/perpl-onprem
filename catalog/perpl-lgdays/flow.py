import datetime
import json
from prefect import flow

J = "C:/Perpl_onprem/state/limitguard-mark.jsonl"
MSK = datetime.timezone(datetime.timedelta(hours=3))

@flow
def perpl_lgdays():
    per = {}
    bad = 0
    with open(J, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
                t = datetime.datetime.fromisoformat(r.get("ts", "").replace("Z", "+00:00"))
            except Exception:
                bad += 1
                continue
            d = t.astimezone(MSK).date().isoformat()
            per[d] = per.get(d, 0) + 1
    for d in sorted(per):
        print("D " + d + " " + str(per[d]))
    print("BAD " + str(bad) + " DAYS " + str(len(per)))

if __name__ == "__main__":
    perpl_lgdays()
