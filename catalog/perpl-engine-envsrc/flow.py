import os
import winreg
from prefect import flow

SENSITIVE = ("KEY", "PASSWORD", "TOKEN", "SECRET", "AUTHTOKEN")
SHOW_VALUE = ("USERPROFILE", "HOME", "OPENCODE_CONFIG", "XDG_CONFIG_HOME", "APPDATA", "PATH")


def norm(val):
    if isinstance(val, list):
        return [str(x) for x in val]
    return [str(val)]


def dump(hive, path, title):
    print("== " + title)
    try:
        k = winreg.OpenKey(hive, path, 0, winreg.KEY_READ)
    except OSError as exc:
        print("   NOT READABLE: " + str(exc))
        return
    i = 0
    with k:
        while True:
            try:
                name, val, _ = winreg.EnumValue(k, i)
            except OSError:
                break
            i += 1
            up = name.upper()
            if "ENVIRONMENTEXTRA" in up:
                print("   " + name + ":")
                for line in norm(val):
                    if "=" in line:
                        key, value = line.split("=", 1)
                        kup = key.upper()
                        if any(s in kup for s in SENSITIVE):
                            print("      " + key + " = <hidden, length " + str(len(value)) + ">")
                        else:
                            print("      " + key + " = " + value)
                continue
            if any(s in up for s in SENSITIVE):
                print("   " + name + " = <hidden, length " + str(len(str(val))) + ">")
            elif any(t in up for t in ("DEEPSEEK", "OPENCODE", "MCP", "AGENT", "NGROK", "PREFECT", "PYTHON")) or up in SHOW_VALUE:
                print("   " + name + " = " + str(val)[:200])


@flow(name="perpl-engine-envsrc")
def main() -> None:
    print("RUNNING AS: " + os.environ.get("USERNAME", "?"))
    dump(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment", "MACHINE ENV")
    dump(winreg.HKEY_CURRENT_USER, r"Environment", "CURRENT USER ENV")
    dump(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\perpl-engine\Parameters", "SERVICE perpl-engine PARAMETERS")
    for cand in [
        r"C:\Users\perpl_eng\AppData\Roaming\opencode\opencode.json",
        r"C:\Users\perpl_eng\AppData\Local\opencode\opencode.json",
        r"C:\Users\perpl_eng\.config\opencode\opencode.jsonc",
        r"C:\Perpl_onprem\releases\opencode\opencode.json",
    ]:
        print("EXISTS " + str(os.path.exists(cand)) + "  " + cand)
    print("DONE")


main()
