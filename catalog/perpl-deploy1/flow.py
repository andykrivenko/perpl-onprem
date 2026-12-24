import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")
SCRIPT = os.path.join(ROOT, "tools", "prefect-deploy-heartbeat.py")

src = '''import asyncio, importlib.util, inspect, os

FLOW = r"C:\\Perpl_onprem\\catalog\\perpl-heartbeat\\flow.py"

spec = importlib.util.spec_from_file_location("perpl_hb_mod", FLOW)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

f = None
for v in vars(mod).values():
    if getattr(v, "name", None) == "perpl-heartbeat":
        f = v
        break
if f is None:
    print("NO_FLOW")
    raise SystemExit(2)

res = f.deploy(work_pool_name="perpl-process", name="perpl-heartbeat", cron="*/10 * * * *")
if inspect.iscoroutine(res):
    res = asyncio.run(res)
print("DEPLOYED", res)
'''
open(SCRIPT, "w").write(src)
print("SCRIPT=%d" % len(src))

env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, SCRIPT], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[-6:]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:160])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-4:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:160])
