import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "hb_epfix.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import DeploymentUpdate
async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        print("BEFORE ep=" + str(d.entrypoint) + " path=" + str(d.path))
        u = await c.update_deployment(d.id, DeploymentUpdate(entrypoint="flow.py:perpl_heartbeat"))
        print("AFTER ep=" + str(u.entrypoint) + " path=" + str(u.path) + " pool=" + str(u.work_pool_name))
        r = await c.create_flow_run_from_deployment(d.id)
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
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
