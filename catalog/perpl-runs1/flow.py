import os, subprocess

ROOT = r"C:\Perpl_onprem"
VENV = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "python.exe")

code = (
"import asyncio\n"
"from prefect.client.orchestration import get_client\n"
"async def m():\n"
"    async with get_client() as c:\n"
"        rs = await c.read_flow_runs(limit=12)\n"
"        for r in rs:\n"
"            print('R', r.name, r.state_type, str(r.expected_start_time)[:19], str(r.state.message)[:60] if r.state and r.state.message else '')\n"
"asyncio.run(m())\n"
)
p = os.path.join(ROOT, "state", "ops", "hb_runs.py")
open(p, "w").write(code)
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([VENV, p], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:14]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
