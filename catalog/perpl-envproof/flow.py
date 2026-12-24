import subprocess
from prefect import flow

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CWD = r"C:\Perpl_onprem\state\engine-env"
CHILD = r"C:\Perpl_onprem\state\engine-env\envnames.js"


@flow(name="perpl-envproof")
def main() -> None:
    p = subprocess.run([NODE, ASI, "env", "--", NODE, CHILD], cwd=CWD, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=120)
    print("RC=" + str(p.returncode))
    print(((p.stdout or "") + (p.stderr or "")).strip()[:1500])
    print("DONE")


main()
