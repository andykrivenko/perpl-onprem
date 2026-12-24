import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "dep_dump.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterDeploymentId
from prefect.client.schemas.sorting import FlowRunSort
async def m():
    async with get_client() as c:
        ds = await c.read_deployments()
        for d in ds:
            print("D", d.name, "|path=" + str(d.path), "|ep=" + str(d.entrypoint), "|pool=" + str(d.work_pool_name))
            rs = await c.read_flow_runs(flow_run_filter=FlowRunFilter(deployment_id=FlowRunFilterDeploymentId(any_=[d.id])), limit=3, sort=FlowRunSort.EXPECTED_START_TIME_DESC)
            for r in rs:
                print("   R", r.name[:16], str(r.state_type)[10:], str(r.expected_start_time)[:19])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:24]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
