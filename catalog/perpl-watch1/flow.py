"""Замер: демоны, журналы аудита."""
import os, time, subprocess

BS = chr(92)
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
ps = ["powershell", "-NoProfile", "-Command",
      "Get-CimInstance Win32_Process -Filter " + chr(34) + "Name='keychain-auth.exe'" + chr(34) + " | ForEach-Object { " + chr(34) + "$($_.ProcessId)|$($_.ExecutablePath)" + chr(34) + " }"]
r = subprocess.run(ps, capture_output=True)
rows = [x.strip() for x in (r.stdout or b"").decode("cp866", "replace").splitlines() if x.strip() and "|" in x]
print("DAEMONS n=" + str(len(rows)))
for x in rows:
    print("  " + x.encode("ascii", "replace").decode("ascii")[:76])

for root in ("C:" + BS + "Perpl_onprem" + BS + "state", "C:" + BS + "Users" + BS + "pplx_svc" + BS + ".agentsecrets"):
    if not os.path.isdir(root):
        continue
    for base, dirs, fs in os.walk(root):
        for f in fs:
            if "audit" not in f.lower():
                continue
            p = os.path.join(base, f)
            try:
                st = os.stat(p)
                n = sum(1 for _ in open(p, "rb"))
            except Exception:
                continue
            print("  A " + f.encode("ascii", "replace").decode("ascii")[:34] + " sz=" + str(st.st_size) + " lines=" + str(n) + " age=" + str(int(time.time() - st.st_mtime)))
