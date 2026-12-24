import os, subprocess, hashlib

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCH = os.path.join(ROOT, "tools", "prefect-schedules.py")
BAK = SCH + ".bak-20261224-081436"
SCRIPT = os.path.join(ROOT, "state", "ops", "dep_fix.py")

b = open(BAK, "rb").read()
open(SCH, "wb").write(b)
print("RESTORED SIZE=%d SHA=%s" % (len(b), hashlib.sha256(b).hexdigest().upper()))

src = '''import asyncio
from prefect.client.orchestration import get_client

async def m():
    async with get_client() as c:
        d = await c.read_deployment_by_name("perpl-heartbeat/perpl-heartbeat")
        print("BEFORE pool=", d.work_pool_name, "path=", d.path, "id=", str(d.id)[:8])
        upd = await c.update_deployment(
            d.id,
            work_pool_name="perpl-process",
            path=r"C:\\Perpl_onprem\\catalog\\perpl-heartbeat",
        )
        print("AFTER pool=", upd.work_pool_name, "path=", upd.path)
        print("SCHED", [(s.schedule.cron if s.schedule else None, str(s.active)) for s in (upd.schedules or [])])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[-6:]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:165])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
