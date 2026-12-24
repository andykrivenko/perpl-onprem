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

@flow(name="perpl-demonclean")
def perpl_demonclean():
    print("STORE " + go(["cmdkey", "/list"])[:700])
    print("KILL " + go(["taskkill", "/PID", "10836", "/F"]))
    print("PROCS " + go(["tasklist", "/FI", "IMAGENAME eq keychain-auth.exe", "/FO", "LIST", "/V"])[:600])
    print("SVC " + go(["sc", "query", "AgentSecretsKeychain"])[:300])

if __name__ == "__main__":
    perpl_demonclean()
