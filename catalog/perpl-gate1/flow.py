import subprocess, json
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
exe = "C:/Users/pplx_svc/.agentsecrets/bin/agentsecrets.exe_3.4.0"
py = "C:/Perpl_onprem/releases/python/python.exe"
code = "import os;v=os.environ.get('DEEPSEEK_API_KEY') or '';print('KEYLEN', len(v.strip()))"
r = subprocess.run([exe, "env", "--", py, "-c", code], capture_output=True, timeout=40)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
print("PROBE RC", r.returncode)
for l in out[:8]:
    print("O|" + clean(l.strip())[:95])
p = "C:/Users/pplx_svc/AppData/Local/keychain-auth/audit.log"
ls = open(p, "rb").read().decode("utf-8", "replace").splitlines()
for l in ls[-3:]:
    try:
        d = json.loads(l)
        print("A|" + str(d.get("timestamp"))[:26] + "|" + str(d.get("action"))[:10] + "|" + str(d.get("result"))[:9] + "|pid " + str(d.get("pid")))
    except Exception:
        print("A|" + clean(l)[:90])
