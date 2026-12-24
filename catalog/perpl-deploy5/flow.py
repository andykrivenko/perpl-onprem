import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "dep_fix2.py")

src = '''import asyncio
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import DeploymentUpdate

async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        fields = sorted(DeploymentUpdate.model_fields.keys())
        print("FIELDS", ",".join(fields)[:300])
        upd = DeploymentUpdate(work_pool_name="perpl-process", path=r"C:\\Perpl_onprem\\catalog\\perpl-heartbeat")
        await c.update_deployment(d.id, upd)
        d2 = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        print("AFTER pool=", d2.work_pool_name, "path=", d2.path)
        print("SCHED", [(s.schedule.cron if s.schedule else None, str(s.active)) for s in (d2.schedules or [])])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[-5:]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:260])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:160])
