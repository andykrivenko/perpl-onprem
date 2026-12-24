import os
ROOT = r"C:\Perpl_onprem"
def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:150]
src = open(os.path.join(ROOT, "tools", "watchdog.ps1"), "r", errors="replace").read()
for i, l in enumerate(src.splitlines(), 1):
    s = l.strip()
    if s.startswith("function") or s.startswith("if (") or s.startswith("} elseif") or "PUBLIC" in s or "schedCount" in s:
        print("%d|%s" % (i, cl(s)))
