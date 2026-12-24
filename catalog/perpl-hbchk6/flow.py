import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_chk6.py")
src = '''import asyncio, datetime, os
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterName
async def m():
    print("NOWUTC", datetime.datetime.utcnow().strftime("%H:%M:%S"))
    async with get_client() as c:
        rs = await c.read_flow_runs(flow_run_filter=FlowRunFilter(name={"like_": "wisteria-swan"}))
        for r in rs:
            print("S", r.name, str(r.state_type)[10:], str(r.start_time)[:19], str(r.end_time)[:19])
asyncio.run(m())
h = os.path.join(r"C:\Perpl_onprem", "state", "ops", "session-heartbeat.txt")
for l in open(h, "r").read().splitlines()[:5]:
    print("H|" + l)
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:10]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:180])
