t = open("C:/Perpl_onprem/tools/watchdog.ps1", encoding="utf-8", errors="replace").read().splitlines()
for i in range(198, len(t)):
    s = t[i].rstrip().encode("ascii", "replace").decode("ascii")
    if s.strip():
        print(str(i + 1) + "|" + s[:100])
print("==INSTALL==")
t2 = open("C:/Perpl_onprem/tools/install-watchdog.ps1", encoding="utf-8", errors="replace").read().splitlines()
for i, ln in enumerate(t2, 1):
    s = ln.rstrip().encode("ascii", "replace").decode("ascii")
    if s.strip():
        print(str(i) + "|" + s[:100])
