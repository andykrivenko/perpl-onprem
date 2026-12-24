import datetime
import json
import shutil
import subprocess
from prefect import flow

HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

@flow
def perpl_childhb():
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
    print("HB ok=" + str(back == content) + " " + json.dumps(back.splitlines()[2], ensure_ascii=True))
    cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name | ConvertTo-Json -Compress"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    txt = out.stdout.strip()
    print("RAW len=" + str(len(txt)))
    rows = json.loads(txt) if txt.startswith("[") or txt.startswith("{") else []
    if isinstance(rows, dict):
        rows = [rows]
    byparent = {}
    names = {}
    for r in rows:
        byparent.setdefault(r.get("ParentProcessId"), []).append(r.get("ProcessId"))
        names[r.get("ProcessId")] = r.get("Name")
    roots = [1648, 13876, 5376, 15048, 17268]
    for root in roots:
        kids = byparent.get(root, [])
        print("ROOT " + str(root) + " " + str(names.get(root)) + " kids=" + json.dumps(kids))
        for k in kids:
            gk = byparent.get(k, [])
            print("  CHILD " + str(k) + " " + str(names.get(k)) + " grand=" + json.dumps([(g, names.get(g)) for g in gk]))

if __name__ == "__main__":
    perpl_childhb()
