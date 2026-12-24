import os
from prefect import flow
B = chr(92)

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

@flow(name="perpl-lchr")
def perpl_lchr():
    mv = os.environ.get("DEEPSEEK_API_KEY")
    print("MACHINE_VAR_IN_PROCESS len=" + str(len(mv)) if mv else "MACHINE_VAR_IN_PROCESS absent")
    for rel in [["state", "backup", "start-opencode.vault.cmd"], ["bin", "start-opencode.cmd"], ["state", "backup", "start-opencode.before-vault.cmd"]]:
        p = "C:" + B + "Perpl_onprem"
        for part in rel:
            p = p + B + part
        print("FILE " + rel[-1] + " exists=" + str(os.path.exists(p)))
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                for i, l in enumerate(f, 1):
                    t = san(l.rstrip())[:170]
                    if t:
                        print("  " + str(i) + "|" + t)

if __name__ == "__main__":
    perpl_lchr()
