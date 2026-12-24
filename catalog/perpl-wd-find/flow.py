import os, time
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
skip = ("releases", "logs", "node_modules", ".git", "backup", "cache", "__pycache__")
root = "C:/Perpl_onprem"
found = []
for base, dirs, files in os.walk(root):
    dirs[:] = [d for d in dirs if d.lower() not in skip]
    if base.count(os.sep) - root.count(os.sep) > 4:
        dirs[:] = []
    for f in files:
        low = f.lower()
        if ("watch" in low) and (low.endswith(".ps1") or low.endswith(".py") or low.endswith(".cmd") or low.endswith(".js")):
            p = base + "/" + f
            try:
                found.append((p, os.path.getsize(p)))
            except Exception:
                pass
print("FOUND=" + str(len(found)))
for p, s in found[:12]:
    print("  " + p.encode("ascii", "replace").decode("ascii") + " " + str(s))
E = "C:/Perpl_onprem/state/watchdog-events.log"
if os.path.exists(E):
    ls = [x.strip() for x in open(E, encoding="utf-8", errors="replace").read().splitlines() if x.strip()]
    print("EVENTS=" + str(len(ls)))
    for x in ls[-26:]:
        print("  e " + x.encode("ascii", "replace").decode("ascii")[:90])
