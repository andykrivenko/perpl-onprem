import os, subprocess
ROOT = "C:/Perpl_onprem"
VENV = ROOT + "/releases/prefect-venv/Scripts/python.exe"
S = ROOT + "/state/ops/ppchk.py"
src = "import asyncio" + chr(10) + "from prefect.client.orchestration import get_client" + chr(10) + "from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterDeploymentId" + chr(10) + "from prefect.client.schemas.sorting import FlowRunSort" + chr(10) + "async def m():" + chr(10) + "    async with get_client() as c:" + chr(10) + "        d = await c.read_deployment_by_name('perpl-public-probe/perpl-public-probe')" + chr(10) + "        rs = await c.read_flow_runs(flow_run_filter=FlowRunFilter(deployment_id=FlowRunFilterDeploymentId(any_=[d.id])), limit=10, sort=FlowRunSort.EXPECTED_START_TIME_DESC)" + chr(10) + "        for r in rs[:10]:" + chr(10) + "            if str(r.state_type) != 'StateType.SCHEDULED':" + chr(10) + "                print('R', r.name[:14], str(r.state_type)[10:], str(r.expected_start_time)[:19])" + chr(10) + "asyncio.run(m())" + chr(10)
open(S, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = ROOT + "/state/prefect-home"
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, S], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:8]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:110])
