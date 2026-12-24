import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "prune2.py")
src = '''import asyncio, datetime
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterDeploymentId, FlowRunFilterState, FlowRunFilterStateType
from prefect.client.schemas.objects import StateType
async def m():
    now = datetime.datetime.now(datetime.timezone.utc)
    async with get_client() as c:
        for dn in ["perpl-heartbeat/perpl-heartbeat", "perpl-public-probe/perpl-public-probe"]:
            d = await c.read_deployment_by_name(dn)
            rs = await c.read_flow_runs(flow_run_filter=FlowRunFilter(
                deployment_id=FlowRunFilterDeploymentId(any_=[d.id]),
                state=FlowRunFilterState(type=FlowRunFilterStateType(any_=[StateType.SCHEDULED]))), limit=100)
            fut = [r for r in rs if r.expected_start_time is not None and r.expected_start_time > now]
            print("DEP", dn, "sched=" + str(len(rs)), "future=" + str(len(fut)), "ep=" + str(d.entrypoint))
            n = 0
            for r in fut:
                await c.delete_flow_run(r.id)
                n += 1
            print("DELETED", dn, str(n))
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:8]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:180])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:180])
