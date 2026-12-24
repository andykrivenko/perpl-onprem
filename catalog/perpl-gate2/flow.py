import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
exe = "C:/Users/pplx_svc/.agentsecrets/bin/agentsecrets.exe_3.4.0"
py = "C:/Perpl_onprem/releases/python/python.exe"
code = "import os;v=os.environ.get('DEEPSEEK_API_KEY') or '';print('KEYLEN', len(v.strip()));print('KEYS', len([k for k in os.environ if k.isupper()]))"
r = subprocess.run([exe, "env", "--", py, "-c", code], capture_output=True, timeout=40)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
print("RC", r.returncode, "N", len(out))
for l in out:
    if "KEYLEN" in l or "KEYS" in l or "rror" in l or "denied" in l.lower():
        print("K|" + clean(l.strip())[:110])
print("TAIL")
for l in out[-3:]:
    print("T|" + clean(l.strip())[:90])
