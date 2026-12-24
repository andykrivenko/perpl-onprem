import datetime
import hashlib
import json
import shutil
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

@flow
def perpl_hbdedupe2():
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
        back = f.read()
    print("HB ok=" + str(back == content) + " " + json.dumps(back.splitlines()[0], ensure_ascii=True) + " " + json.dumps(back.splitlines()[2], ensure_ascii=True))

if __name__ == "__main__":
    perpl_hbdedupe2()
