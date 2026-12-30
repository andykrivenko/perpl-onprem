"""Self-healing diagnostics for the secrets store. Prints no secret values."""
import os
import subprocess

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CLIDIR = r"C:\Perpl_onprem\releases\agentsecrets-cli"
SVC = r"C:\Users\pplx_svc"
ROOT_BIN = r"C:\Perpl_onprem\bin\agentsecrets.exe_3.4.0"
PROFILE_BIN = SVC + r"\.agentsecrets\bin\agentsecrets.exe_3.4.0"
# FOK keeps the CLI in <Root>\bin; laptop_2 keeps it in the service profile.
# Both are tried in that order, and the FOK path is returned when neither exists.
AS_BIN = ROOT_BIN if os.path.exists(ROOT_BIN) else (PROFILE_BIN if os.path.exists(PROFILE_BIN) else ROOT_BIN)
ASCLI = r"C:\Perpl_onprem\state\ascli"


def clean(text):
    return text.encode("ascii", "replace").decode("ascii")


def svcenv():
    e = dict(os.environ)
    e.update(USERPROFILE=SVC, HOME=SVC, APPDATA=SVC + r"\AppData\Roaming", LOCALAPPDATA=SVC + r"\AppData\Local")
    return e


def run(label, cmd, cwd, env, args, tail=40):
    try:
        r = subprocess.run(cmd + args, cwd=cwd, env=env, capture_output=True, text=True,
                           errors="replace", timeout=240)
    except Exception as ex:
        print("CMD " + label + " " + type(ex).__name__)
        return
    print("CMD " + label + " rc=" + str(r.returncode))
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    lines = [x for x in out.splitlines() if x.strip()]
    for line in lines[-tail:]:
        print("  " + clean(line)[:220])


def main():
    e = svcenv()
    print("USER " + os.environ.get("USERNAME", "?"))
    run("bin-version", [AS_BIN], ASCLI, e, ["--version"], tail=5)
    run("node-version", [NODE, ASI], CLIDIR, e, ["--version"], tail=5)
    run("bin-doctor", [AS_BIN], ASCLI, e, ["doctor"], tail=45)
    run("node-doctor", [NODE, ASI], CLIDIR, e, ["doctor"], tail=45)


if __name__ == "__main__":
    main()
