import datetime
import json
from prefect import flow

J = "C:/Perpl_onprem/state/limitguard-mark.jsonl"
MSK = datetime.timezone(datetime.timedelta(hours=3))

def parse_ts(s):
    s = s.replace("Z", "+00:00")
    return datetime.datetime.fromisoformat(s)

@flow
def perpl_lgdaily():
    today = datetime.datetime.now(MSK).date()
    day = (today - datetime.timedelta(days=1)).isoformat()
    total = 0
    by_cat = {}
    by_dec = {}
    by_res = {}
    ses = set()
    nbytes = 0
    clen_bad = 0
    odd = 0
    with open(J, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
                t = parse_ts(r.get("ts", ""))
            except Exception:
                clen_bad += 1
                continue
            if t.astimezone(MSK).date().isoformat() != day:
                continue
            total += 1
            by_cat[r.get("category", "-")] = by_cat.get(r.get("category", "-"), 0) + 1
            by_dec[r.get("decision", "-")] = by_dec.get(r.get("decision", "-"), 0) + 1
            res = r.get("result", "-")
            by_res[res] = by_res.get(res, 0) + 1
            if res not in ("ok", "seen", "started"):
                odd += 1
            if r.get("session") not in (None, "", "no-session", "service"):
                ses.add(r.get("session"))
            c = r.get("clen")
            if c not in (None, ""):
                try:
                    nbytes += int(c)
                except Exception:
                    pass
    top = sorted(by_cat.items(), key=lambda x: -x[1])[:6]
    print("DAY " + day + " TOTAL " + str(total) + " SESSIONS " + str(len(ses)) + " ODD " + str(odd))
    print("CAT " + json.dumps(top, ensure_ascii=True))
    print("DEC " + json.dumps(sorted(by_dec.items(), key=lambda x: -x[1]), ensure_ascii=True))
    print("RES " + json.dumps(sorted(by_res.items(), key=lambda x: -x[1]), ensure_ascii=True))
    print("BYTES " + str(nbytes) + " BADLINES " + str(clen_bad))

if __name__ == "__main__":
    perpl_lgdaily()
