import os, subprocess, time
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
r = subprocess.run(["whoami"], capture_output=True)
print("WHO", clean((r.stdout + r.stderr).decode("cp1251", "replace")).strip()[:40])
p = "C:/Users/pplx_svc/.agentsecrets/config.json"
print("EXISTS", os.path.exists(p))
if os.path.exists(p):
    st = os.stat(p)
    print("SIZE", st.st_size, "MTIME_UTC", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(st.st_mtime)))
