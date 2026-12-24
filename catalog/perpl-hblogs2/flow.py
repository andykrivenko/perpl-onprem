import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_logs2.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowFilter, LogFilter, LogFilterFlowRunId
from prefect.client.schemas.sorting import FlowRunSort
async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        rs = await c.read_flow_runs(flow_filter=FlowFilter(id={"any_": [d.flow_id]}), limit=10, sort=FlowRunSort.EXPECTED_START_TIME_DESC)
        bad = [r for r in rs if str(r.state_type) == "StateType.CRASHED"]
        rid = bad[0].id
        print("RUN", bad[0].name, str(bad[0].start_time)[:19])
        logs = await c.read_logs(log_filter=LogFilter(flow_run_id=LogFilterFlowRunId(any_=[rid])), limit=40)
        for lg in logs:
            m2 = str(lg.message)
            if "Error" in m2 or "error" in m2 or "Traceback" in m2 or "Script" in m2:
                print("SEG", m2[-420:].replace(chr(10), " | "))
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:6]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:500])
