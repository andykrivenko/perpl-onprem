import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_chk5.py")
src = '''import asyncio, datetime
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowFilter
from prefect.client.schemas.sorting import FlowRunSort
async def m():
    print("NOWUTC", datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"))
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        rs = await c.read_flow_runs(flow_filter=FlowFilter(id={"any_": [d.flow_id]}), limit=12, sort=FlowRunSort.EXPECTED_START_TIME_DESC)
        for r in rs[:12]:
            print("R", r.name[:16], str(r.state_type)[10:], str(r.expected_start_time)[:19], str(r.start_time)[:19])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:13]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:180])
