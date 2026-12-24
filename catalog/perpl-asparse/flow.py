import json, collections

f = r"C:\Users\pplx_svc\AppData\Local\keychain-auth\audit.log"
rows = []
bad = 0
with open(f, "r", encoding="utf-8", errors="replace") as fh:
    for line in fh:
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            bad += 1
print("LINES " + str(len(rows)) + " badjson=" + str(bad))

recent = [r for r in rows if str(r.get("timestamp","")) >= "2026-12-22T14:50"]
print("RECENT " + str(len(recent)))
cnt = collections.Counter()
for r in recent:
    cnt[(r.get("action"), str(r.get("result"))[:24])] += 1
for k, v in cnt.most_common(15):
    print("  CNT " + str(k) + " = " + str(v))

reads = [r for r in recent if r.get("action") == "read"]
print("READS " + str(len(reads)))
for r in reads[-4:]:
    s = json.dumps({k: r.get(k) for k in ("timestamp","pid","binary_path","service","targets","result","error")}, ensure_ascii=True)
    print("  R " + s[:700])

old = [r for r in rows if "2026-12-22T14:00" <= str(r.get("timestamp","")) < "2026-12-22T14:50"]
print("EARLIER " + str(len(old)))
cnt2 = collections.Counter()
for r in old:
    cnt2[(r.get("action"), str(r.get("result"))[:24])] += 1
for k, v in cnt2.most_common(10):
    print("  OLD " + str(k) + " = " + str(v))
print("RC 0")
