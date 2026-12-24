import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_chk3.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterName
async def m():
    async with get_client() as c:
        rs = await c.read_flow_runs(flow_run_filter=FlowRunFilter(name={"like_": "electric-reindeer"}))
        for r in rs:
            print("S", r.name, str(r.state_type), str(r.state_name), str(r.start_time)[:19])
        if rs:
            from prefect.client.schemas.filters import LogFilter, LogFilterFlowRunId
            logs = await c.read_logs(log_filter=LogFilter(flow_run_id=LogFilterFlowRunId(any_=[rs[0].id])), limit=10)
            for lg in logs:
                print("M", str(lg.level), str(lg.message)[:130].replace(chr(10), " "))
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:14]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:180])
h = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
if os.path.exists(h):
    for i, l in enumerate(open(h, "r").read().splitlines()[:6]):
        print("H|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:160])
