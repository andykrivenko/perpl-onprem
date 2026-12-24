"""Цепочка запуска движка: чем вызывается агент хранилища и что в параметрах службы."""
import os
import winreg

FILES = [r"C:\Perpl_onprem\state\backup\start-opencode.vault.cmd",
         r"C:\Perpl_onprem\bin\start-opencode-inner.cmd"]
for f in FILES:
    if os.path.exists(f):
        s = open(f, encoding="utf-8", errors="replace").read()
        print("F " + os.path.basename(f) + " sz=" + str(len(s)))
        for ln in s.splitlines():
            low = ln.lower()
            if "agentsecrets" in low or ("env" in low and "secret" in low) or "userprofile" in low:
                print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:96])
    else:
        print("F " + os.path.basename(f) + " MISSING")

for sk in ("perpl-engine",):
    try:
        k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                           "SYSTEM\CurrentControlSet\Services\" + sk + "\Parameters")
        for name in ("Application", "AppDirectory"):
            try:
                v, _ = winreg.QueryValueEx(k, name)
                print("R " + name + "=" + str(v).encode("ascii", "replace").decode("ascii")[:80])
            except Exception:
                print("R " + name + " NO")
        try:
            v, _ = winreg.QueryValueEx(k, "AppEnvironmentExtra")
            t = str(v)
            print("R ENV len=" + str(len(t)) + " path=" + str("PATH=" in t) +
                  " agsec=" + str("AGENTSECRETS" in t.upper()) + " prof=" + str("USERPROFILE" in t.upper()))
        except Exception:
            print("R ENV NO")
    except Exception as ex:
        print("R OPEN " + str(ex)[:50])
