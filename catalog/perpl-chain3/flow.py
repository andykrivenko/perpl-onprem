"""Полная строка запуска агента хранилища и состав его каталога bin."""
import os

F = r"C:\Perpl_onprem\state\backup\start-opencode.vault.cmd"
s = open(F, encoding="utf-8", errors="replace").read()
for ln in s.splitlines():
    low = ln.lower()
    if "agentsecrets" in low or "asi" in low:
        print("L>" + ln.strip().encode("ascii", "replace").decode("ascii")[:230])

D = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin"
print("EX=" + os.path.exists(D))
if os.path.exists(D):
    for f in sorted(os.listdir(D))[:10]:
        p = os.path.join(D, f)
        print("  " + f.encode("ascii", "replace").decode("ascii")[:50] + " " + str(os.path.getsize(p)))
