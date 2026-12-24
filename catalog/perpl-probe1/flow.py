import os, subprocess
ROOT = r"C:\Perpl_onprem"
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]
def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")
print("PIPE=" + cl(runps("(Get-ChildItem \\\\.\\pipe\\ | Where-Object { $_.Name -like 'keychain*' } | ForEach-Object { $_.Name }) -join ','").strip()))
print("PGREADY=%s" % os.path.isfile(os.path.join(ROOT, "releases", "pgsql", "bin", "pg_isready.exe")))
print("PGR=" + cl(runps("& '" + os.path.join(ROOT, "releases", "pgsql", "bin", "pg_isready.exe") + "' -h 127.0.0.1 -p 5432 2>&1").strip())[:60])
