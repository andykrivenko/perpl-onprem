"""Подключение к пайпу, выбор профиля, источник сообщений инъекции."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
PAT = ["pipe", "Dial", "LOCALAPPDATA", ".agentsecrets", "Injecting", "No secrets found",
       "autoStart", "AutoStart", "not running"]
files = []
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if f.endswith(".go"):
            files.append(os.path.join(base, f))
for pat in PAT:
    out = []
    for p in files:
        try:
            s = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if pat in s:
            for i, ln in enumerate(s.splitlines(), 1):
                if pat in ln:
                    out.append(os.path.basename(p) + ":" + str(i) + " " + ln.strip()[:80])
                    break
    print("P " + pat + " n=" + str(len(out)))
    for o in out[:2]:
        print("  " + o.encode("ascii", "replace").decode("ascii"))
