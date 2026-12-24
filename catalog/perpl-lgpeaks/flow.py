import json
from prefect import flow

J = "C:/Perpl_onprem/state/limitguard-mark.jsonl"

@flow
def perpl_lgpeaks():
    total = 0
    permin = {}
    perse = {}
    maxb = 0
    maxb_who = ""
    maxb_ts = ""
    ses = set()
    with open(J, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            total += 1
            t = str(r.get("ts", ""))
            who = str(r.get("session") or r.get("who") or "-")
            ses.add(who)
            k = who + "|" + t[:16]
            permin[k] = permin.get(k, 0) + 1
            s = t[:19]
            perse[s] = perse.get(s, 0) + 1
            c = r.get("clen")
            if c not in (None, ""):
                try:
                    v = int(c)
                except Exception:
                    continue
                if v > maxb:
                    maxb = v
                    maxb_who = who
                    maxb_ts = t
    topmin = sorted(permin.items(), key=lambda x: -x[1])[:5]
    topsec = sorted(perse.items(), key=lambda x: -x[1])[:3]
    print("TOTAL " + str(total) + " SESS " + str(len(ses)))
    print("TOPMIN " + json.dumps(topmin, ensure_ascii=True))
    print("TOPSEC " + json.dumps(topsec, ensure_ascii=True))
    print("MAXB " + str(maxb) + " WHO " + maxb_who + " TS " + maxb_ts)
    print("LIMITS 60 2097152 8")

if __name__ == "__main__":
    perpl_lgpeaks()
