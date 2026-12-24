import subprocess
from prefect import flow

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def go(cmd, t=20):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=t)
        return san(((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace"))
    except Exception as e:
        return "ERR " + type(e).__name__

@flow(name="perpl-svcchk")
def perpl_svcchk():
    print("SVC " + go(["sc", "query", "AgentSecretsKeychain"])[:400])

if __name__ == "__main__":
    perpl_svcchk()
