import datetime
import json
import os
import shutil
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"
J = "C:/Perpl_onprem/state/limitguard.jsonl"

@flow
def perpl_lgstats():
    with open(HB, "r", encoding="utf-8") as f:
        raw = f.read()
    lines = raw.splitlines()
    prev = lines[0].split()[0] if lines else ""
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content = now + " working" + chr(10) + "auto_prev=" + prev + chr(10) + "agent=" + now + " status=working note=task7-step1-count-journal" + chr(10)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(HB, HB + ".bak-" + ts)
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(content)
    with open(HB, "r", encoding="utf-8") as f:
        print("HB ok=" + str(f.read() == content))
    print("EXISTS " + str(os.path.exists(J)))
    if not os.path.exists(J):
        return
    print("SIZE " + str(os.path.getsize(J)))
    total = 0
    keys = set()
    bad = 0
    permin = {}
    maxb = 0
    maxb_who = ""
    perse = {}
    with open(J, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                bad += 1
                continue
            total += 1
            keys.update(r.keys())
            t = r.get("ts", "")
            who = str(r.get("session") or r.get("who") or "-")
            m = t[:16]
            k = who + "|" + m
            permin[k] = permin.get(k, 0) + 1
            s = t[:19]
            perse[s] = perse.get(s, 0) + 1
            c = r.get("clen")
            if c not in (None, ""):
                try:
                    v = int(c)
                    if v > maxb:
                        maxb = v
                        maxb_who = who
                except Exception:
                    pass
    topmin = sorted(permin.items(), key=lambda x: -x[1])[:5]
    topsec = sorted(perse.items(), key=lambda x: -x[1])[:3]
    print("TOTAL " + str(total) + " BAD " + str(bad) + " SESS " + str(len(set(k.split("|")[0] for k in permin))))
    print("KEYS " + json.dumps(sorted(keys), ensure_ascii=True))
    print("TOPMIN " + json.dumps(topmin, ensure_ascii=True))
    print("TOPSEC " + json.dumps(topsec, ensure_ascii=True))
    print("MAXB " + str(maxb) + " WHO " + maxb_who)

if __name__ == "__main__":
    perpl_lgstats()
