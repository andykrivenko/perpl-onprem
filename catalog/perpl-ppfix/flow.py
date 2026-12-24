import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "pp_fix.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import DeploymentUpdate
from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterDeploymentId
from prefect.client.schemas.sorting import FlowRunSort
async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-public-probe/perpl-public-probe")
        print("BEFORE ep=" + str(d.entrypoint) + " path=" + str(d.path))
        rs = await c.read_flow_runs(flow_run_filter=FlowRunFilter(deployment_id=FlowRunFilterDeploymentId(any_=[d.id])), limit=14, sort=FlowRunSort.EXPECTED_START_TIME_DESC)
        for r in rs[:14]:
            if str(r.state_type) != "StateType.SCHEDULED":
                print("R", r.name[:16], str(r.state_type)[10:], str(r.expected_start_time)[:19])
        await c.update_deployment(d.id, DeploymentUpdate(entrypoint="flow.py:perpl_public_probe_flow"))
        d2 = await c.read_deployment_by_name("perpl-public-probe/perpl-public-probe")
        print("AFTER ep=" + str(d2.entrypoint) + " path=" + str(d2.path) + " pool=" + str(d2.work_pool_name))
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:14]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
