t = open("C:/Perpl_onprem/tools/watchdog.ps1", encoding="utf-8", errors="replace").read().splitlines()
for i in range(128, len(t)):
    s = t[i].rstrip().encode("ascii", "replace").decode("ascii")
    if s.strip():
        print(str(i + 1) + "|" + s[:110])
