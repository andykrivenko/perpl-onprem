import json
import os
import shutil
import winreg
from prefect import flow

@flow
def perpl_nodefind():
    for svc in ["perpl-limit", "perpl-engine", "perpl-bridge"]:
        p = "SYSTEM\\\\CurrentControlSet\\\\Services\\\\" + svc + "\\\\Parameters"
        try:
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, p)
            app = winreg.QueryValueEx(k, "Application")[0]
            print("SVC " + svc + " app=" + json.dumps(str(app)))
            try:
                args = winreg.QueryValueEx(k, "AppParameters")[0]
                print("SVC " + svc + " args=" + json.dumps(str(args)))
            except Exception:
                pass
            winreg.CloseKey(k)
        except Exception as e:
            print("SVC " + svc + " err=" + json.dumps(str(e)[:120]))
    print("WHICH " + json.dumps(shutil.which("node")))
    print("PATH " + json.dumps(os.environ.get("PATH", "")[:400]))
    for d in ["C:/Program Files/nodejs", "C:/Program Files (x86)/nodejs", "C:/nodejs", "C:/Perpl_onprem/bin", "C:/Perpl_onprem/tools"]:
        try:
            names = [n for n in os.listdir(d) if "node" in n.lower()]
            print("DIR " + d + " " + json.dumps(names[:12]))
        except Exception as e:
            print("DIR " + d + " err")

if __name__ == "__main__":
    perpl_nodefind()
