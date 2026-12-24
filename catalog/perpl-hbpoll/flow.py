import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_poll.py")

src = '''import asyncio, os, time, datetime
from prefect.client.orchestration import get_client

HB = r"C:\\Perpl_onprem\\state\\ops\\session-heartbeat.txt"

async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        for s in (d.schedules or []):
            print("TZ", getattr(s.schedule, "timezone", None), getattr(s.schedule, "cron", None))
    print("START", open(HB).read().replace("\\n", " / "))
    prev = open(HB).read()
    for i in range(9):
        time.sleep(12)
        cur = open(HB).read()
        if cur != prev:
            print("CHANGED", cur.replace("\\n", " / "))
            prev = cur
    print("END", open(HB).read().replace("\\n", " / "))
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:8]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
