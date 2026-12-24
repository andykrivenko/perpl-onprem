import os, subprocess
ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "dep_paths.py")
src = '''import asyncio
from prefect.client.orchestration import get_client
async def m():
    async with get_client() as c:
        for nm in ("perpl-public-probe/perpl-public-probe", "cred-scan/cred-scan", "perpl-heartbeat/perpl-heartbeat"):
            d = await c.read_deployment_by_name(nm)
            print("N", d.name, "| pool=", d.work_pool_name, "| entry=", d.entrypoint, "| path=", d.path, "| upd=", str(d.updated)[:19])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:5]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:200])
