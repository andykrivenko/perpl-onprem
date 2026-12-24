"""Логика env и клиента: поднимается ли демон при недоступном пайпе."""
import os

SRC = r"C:\Perpl_onprem\releases\as-src\agentsecrets-main"
KW = ("func ", "daemon", "Daemon", "pipe", "Pipe", "Dial", "Ensure", "ensure", "spawn",
      "start", "Start", "connect", "Connect")
targets = []
for base, dirs, fs in os.walk(SRC):
    for f in fs:
        if f in ("env.go", "client.go"):
            targets.append(os.path.join(base, f))
for p in targets:
    s = open(p, encoding="utf-8", errors="replace").read().splitlines()
    print("== " + os.path.basename(p) + " L=" + str(len(s)))
    shown = 0
    for i, ln in enumerate(s, 1):
        if any(k in ln for k in KW) and shown < 11:
            print(str(i) + ">" + ln.strip().encode("ascii", "replace").decode("ascii")[:96])
            shown += 1
