import subprocess
from prefect import flow

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CWD = r"C:\Perpl_onprem\state\engine-env"

COMMANDS = [
    ["environment", "--help"],
    ["environment", "copy", "--help"],
    ["secrets", "delete", "--help"],
    ["environment", "list"],
]


@flow(name="perpl-ashelp")
def main() -> None:
    for args in COMMANDS:
        print("=== " + " ".join(args))
        p = subprocess.run([NODE, ASI] + args, cwd=CWD, capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = (p.stdout or "").strip()
        err = (p.stderr or "").strip()
        if out:
            print(out[:2500])
        if err:
            print("STDERR: " + err[:800])
        print("RC: " + str(p.returncode))
    print("DONE")


main()
