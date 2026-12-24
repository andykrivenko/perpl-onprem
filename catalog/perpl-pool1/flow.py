import os, glob, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "state", "ops", "pool_chk.py")

print("LOGS=%r" % sorted([os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "logs", "*")) if "worker" in p or "prefect" in p])[:8])

src = '''import asyncio
from prefect.client.orchestration import get_client
async def m():
    async with get_client() as c:
        try:
            p = await c.read_work_pool("perpl-process")
            print("POOL", p.name, "type=", p.type, "status=", str(getattr(p, "status", "")), "base_job=", str(getattr(p, "base_job_template", ""))[:40])
        except Exception as e:
            print("POOL_ERR", str(e)[:80])
        try:
            ws = await c.read_workers_for_work_pool("perpl-process")
            print("WORKERS", len(ws))
            for w in ws[:4]:
                print(" W", str(w.name)[:24], str(w.status)[:16], str(w.last_heartbeat_time)[:19])
        except Exception as e:
            print("W_ERR", str(e)[:100])
asyncio.run(m())
'''
open(SCRIPT, "w").write(src)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:8]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:180])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
