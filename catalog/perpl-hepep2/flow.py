import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_epfix2.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import DeploymentUpdate
async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        print("NOW1 ep=" + str(d.entrypoint) + " path=" + str(d.path) + " pool=" + str(d.work_pool_name))
        await c.update_deployment(d.id, DeploymentUpdate(entrypoint="flow.py:perpl_heartbeat"))
        d2 = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        print("NOW2 ep=" + str(d2.entrypoint) + " path=" + str(d2.path) + " pool=" + str(d2.work_pool_name))
        r = await c.create_flow_run_from_deployment(d2.id)
        print("RUN", r.name, str(r.id))
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:8]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
