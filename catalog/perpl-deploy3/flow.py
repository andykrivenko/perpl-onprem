import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "dep_inspect.py")

src = '''import asyncio
from prefect.client.orchestration import get_client

async def m():
    async with get_client() as c:
        for nm in ("perpl-public-probe/perpl-public-probe", "cred-scan/cred-scan", "perpl-heartbeat/perpl-heartbeat"):
            try:
                d = await c.read_deployment_by_name(nm)
            except Exception as e:
                print("ERR", nm, str(e)[:60])
                continue
            print("NAME", d.name)
            print(" ENTRY", d.entrypoint, "| PATH", d.path)
            print(" POOL", d.work_pool_name, "| PULL", d.pull_steps and len(d.pull_steps))
            print(" SCHED", [(s.schedule.cron if s.schedule else None, str(s.active)) for s in (d.schedules or [])])
            print(" PARAMS", str(d.parameters)[:60], "| VER", d.version)
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:20]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:165])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
