import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_hist3.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowFilter
from prefect.client.schemas.sorting import FlowRunSort
async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        rs = await c.read_flow_runs(flow_filter=FlowFilter(id={"any_": [d.flow_id]}), limit=24, sort=FlowRunSort.EXPECTED_START_TIME_DESC)
        past = [r for r in rs if str(r.state_type) != "StateType.SCHEDULED"]
        print("PAST_N", len(past))
        for r in past[:4]:
            print("R", str(r.state_type), str(r.expected_start_time)[:19], str(r.start_time)[:19])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:6]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
print("MON")
for l in open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()[-1:]:
    print("H|" + "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:180])
