import os

ROOT = r"C:\Perpl_onprem"

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:175]

src = open(os.path.join(ROOT, "tools", "watchdog.ps1"), "r", errors="replace").read()
keys = ("prefect", "Prefect", "cooldown", "Cooldown", "Minutes", "state\\", "4020", "4200", "param(")
for l in src.splitlines():
    s = l.strip()
    if any(k in s for k in keys):
        print("W|" + cl(s))
print("MON")
lines = open(os.path.join(ROOT, "state", "ops", "hb_monitor.log")).read().strip().splitlines()
for l in lines[-3:]:
    print("L|" + cl(l))
