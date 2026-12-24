import datetime
import hashlib
import json
import shutil
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

@flow
def perpl_hbdedupe():
    with open(HB, "r", encoding="utf-8") as f:
        raw = f.read()
    print("BEFORE " + json.dumps(raw, ensure_ascii=True))
    lines = raw.splitlines()
    prev = ""
    if lines:
        prev = lines[0].split()[0]
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    content = now + " working\nauto_prev=" + prev + "\nagent=" + now + " status=working note=dedupe-idle-alert\n"
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(HB, HB + ".bak-" + ts)
    with open(HB, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    with open(HB, "r", encoding="utf-8") as f:
        back = f.read()
    print("AFTER " + json.dumps(back, ensure_ascii=True))
    print("ok=" + str(back == content) + " bytes=" + str(len(back.encode("utf-8"))) + " sha16=" + hashlib.sha256(back.encode("utf-8")).hexdigest()[:16])

if __name__ == "__main__":
    perpl_hbdedupe()
