import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")

code = (
"import asyncio\n"
"from prefect.client.orchestration import get_client\n"
"from prefect.client.schemas.sorting import FlowRunSort\n"
"async def m():\n"
"    async with get_client() as c:\n"
"        rs = await c.read_flow_runs(limit=10, sort=FlowRunSort.EXPECTED_START_TIME_DESC)\n"
"        for r in rs:\n"
"            msg = (r.state.message or '') if r.state else ''\n"
"            print('R', r.name, str(r.state_type), str(r.expected_start_time)[:19], msg[:70])\n"
"asyncio.run(m())\n"
)
p = os.path.join(ROOT, "state", "ops", "hb_runs2.py")
open(p, "w").write(code)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, p], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:12]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:160])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:140])
