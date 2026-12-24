"""Путь dest и справка keychain-auth register."""
import os, subprocess

p = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
ls = open(p, encoding="utf-8", errors="replace").read().splitlines()
print("##### dest")
for i, ln in enumerate(ls, 1):
    s = ln.strip()
    if s.startswith("const dest") or "homedir" in s or "'.agentsecrets'" in s or '"agentsecrets"' in s:
        print("  " + str(i) + " " + s.encode("ascii", "replace").decode("ascii")[:76])

KC = r"C:\Perpl_onprem\bin\keychain-auth.exe"
print("KC_EXISTS=" + str(os.path.exists(KC)))
r = subprocess.run([KC, "register", "--help"], capture_output=True)
out = (r.stdout or b"") + (r.stderr or b"")
txt = out.decode("utf-8", "replace")
print("RC=" + str(r.returncode) + " LEN=" + str(len(txt)))
for ln in txt.splitlines()[:14]:
    print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:76])
