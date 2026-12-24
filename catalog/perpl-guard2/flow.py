import subprocess
from prefect import flow
B = chr(92)
G = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "engine-switch-guard.cmd"

@flow(name="perpl-guard2")
def perpl_guard2():
    p = subprocess.run(["cmd.exe", "/c", G, "switch"], capture_output=True, timeout=120)
    out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp866", "replace")
    print("RC " + str(p.returncode))
    print("MSG " + out.encode("ascii", "backslashreplace").decode("ascii")[:400])

if __name__ == "__main__":
    perpl_guard2()
