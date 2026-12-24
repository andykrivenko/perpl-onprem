import os, subprocess, time
ROOT = r"C:\Perpl_onprem"
CLI = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "prefect.exe")
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([CLI, "deployment", "run", "perpl-heartbeat/perpl-heartbeat"], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[:4]:
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:150])
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-2:]:
    print("E|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in l)[:120])
