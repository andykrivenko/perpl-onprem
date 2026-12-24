import datetime
import json
import os
import shutil
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"
J = "C:/Perpl_onprem/state/limitguard-mark.jsonl"

@flow
def perpl_lgjinfo():
    with open(HB, "r", encoding="utf-8") as f:
        raw = f.read()
    lines = raw.splitlines()
    prev = lines[0].split()[0] if lines else ""
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content = now + " working" + chr(10) + "auto_prev=" + prev + chr(10) + "agent=" + now + " status=working note=dedupe-idle-alert" + chr(10)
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
    with open(J, "r", encoding="utf-8") as f:
        all_lines = f.read().splitlines()
    print("LINES " + str(len(all_lines)))
    for i in [0, 1, len(all_lines) - 2, len(all_lines) - 1]:
        if 0 <= i < len(all_lines):
            print("S " + str(i) + " " + json.dumps(all_lines[i][:400], ensure_ascii=True))
    keys = set()
    bad = 0
    for l in all_lines:
        try:
            keys.update(json.loads(l).keys())
        except Exception:
            bad += 1
    print("KEYS " + json.dumps(sorted(keys), ensure_ascii=True) + " BAD " + str(bad))

if __name__ == "__main__":
    perpl_lgjinfo()
