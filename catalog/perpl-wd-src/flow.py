import time
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
for p in ["C:/Perpl_onprem/tools/watchdog.ps1", "C:/Perpl_onprem/tools/install-watchdog.ps1"]:
    print("===== " + p)
    try:
        t = open(p, encoding="utf-8", errors="replace").read()
    except Exception as e:
        print("ERR " + str(e)[:80]); continue
    ls = t.splitlines()
    print("SIZE=" + str(len(t)) + " LINES=" + str(len(ls)))
    for i, ln in enumerate(ls, 1):
        s = ln.rstrip().encode("ascii", "replace").decode("ascii")
        if s.strip():
            print(str(i) + "|" + s[:120])
