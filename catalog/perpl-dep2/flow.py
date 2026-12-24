import os, subprocess, datetime

ROOT = r"C:\Perpl_onprem"
HB = os.path.join(ROOT, "state", "ops", "session-heartbeat.txt")
CLI = os.path.join(ROOT, "releases", "prefect-venv", "Scripts", "prefect.exe")

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

print("NOW=%s" % datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
print("HB=%r" % open(HB, "r").read())
env = dict(os.environ)
env["PREFECT_HOME"] = os.path.join(ROOT, "state", "prefect-home")
env["PREFECT_API_URL"] = "http://127.0.0.1:4200/api"
c = subprocess.run([CLI, "deployment", "ls"], capture_output=True, env=env)
print("RC=%d" % c.returncode)
for l in c.stdout.decode("cp1251", "replace").strip().splitlines()[-8:]:
    print("D|" + cl(l))
for l in c.stderr.decode("cp1251", "replace").strip().splitlines()[-3:]:
    print("E|" + cl(l))
