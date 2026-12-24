import os
import subprocess
from prefect import flow
B = chr(92)
NODE = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
ASI = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
CODE = "process.stdout.write('KL:' + (process.env.DEEPSEEK_API_KEY||'').length + ':VN:' + (process.env.NGROK_AUTHTOKEN||'').length)"
LAUNCHER = "C:" + B + "Perpl_onprem" + B + "bin" + B + "start-opencode.cmd"
OVERRIDE = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "gate-cwd-override.txt"


def launcher_cwd():
    try:
        with open(LAUNCHER, "r", encoding="cp1251", errors="replace") as f:
            for line in f:
                s = line.strip()
                if s.lower().startswith("cd /d "):
                    return s[6:].strip().strip('"')
    except Exception:
        return ""
    return ""


@flow(name="perpl-vault-gate")
def perpl_vault_gate():
    lc = launcher_cwd()
    src = "launcher"
    try:
        if os.path.exists(OVERRIDE):
            with open(OVERRIDE, "r", encoding="ascii", errors="replace") as f:
                ov = f.read().strip()
            if ov:
                lc = ov
                src = "override"
    except Exception:
        pass
    lcok = bool(lc) and os.path.isdir(lc)
    txt = ""
    try:
        p = subprocess.run([NODE, ASI, "env", "--", NODE, "-e", CODE], capture_output=True, timeout=60, cwd=(lc if lcok else None))
        raw = (p.stdout or b"") + (p.stderr or b"")
        txt = raw.decode("cp1251", "replace")
    except Exception as e:
        txt = "ERR " + str(e)
    low = txt.lower()
    nosecrets = "no secrets found" in low
    reauth = "re-authoriz" in low
    denied = "unregistered_binary" in low or "sec-403" in low or "denied" in low
    keylen = 0
    vaultkey = 0
    for part in txt.replace(chr(10), " ").split():
        if part.startswith("KL:"):
            seg = part[3:].split(":")
            try:
                keylen = int(seg[0].strip("."))
            except Exception:
                keylen = 0
            if len(seg) > 2 and seg[1] == "VN":
                try:
                    vaultkey = int(seg[2].strip("."))
                except Exception:
                    vaultkey = 0
    print("GATE_LCDIR src=" + src + " ok=" + str(lcok) + " dir=" + (lc or "none"))
    ok = (keylen > 0) and (vaultkey > 0) and (not nosecrets) and (not denied) and lcok
    verdict = "OK" if ok else "FAIL"
    print("GATE keylen=" + str(keylen) + " nosecrets=" + str(nosecrets) + " reauth=" + str(reauth) + " denied=" + str(denied) + " verdict=" + verdict + " vaultkey=" + str(vaultkey) + " lcwd=" + ("OK" if lcok else "MISSING"))
    return verdict


if __name__ == "__main__":
    perpl_vault_gate()
