import hashlib
import shutil
import time
from prefect import flow
B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "catalog" + B + "perpl-vault-gate" + B + "flow.py"
NEW = "import os\nimport subprocess\nfrom prefect import flow\nB = chr(92)\nNODE = \"C:\" + B + \"Perpl_onprem\" + B + \"releases\" + B + \"node\" + B + \"node-v22.24.0-win-x64\" + B + \"node.exe\"\nASI = \"C:\" + B + \"Perpl_onprem\" + B + \"releases\" + B + \"agentsecrets-cli\" + B + \"node_modules\" + B + \"@the-17\" + B + \"agentsecrets\" + B + \"bin\" + B + \"agentsecrets.js\"\nCODE = \"process.stdout.write('KL:' + (process.env.DEEPSEEK_API_KEY||'').length + ':VN:' + (process.env.NGROK_AUTHTOKEN||'').length)\"\nLAUNCHER = \"C:\" + B + \"Perpl_onprem\" + B + \"bin\" + B + \"start-opencode.cmd\"\nOVERRIDE = \"C:\" + B + \"Perpl_onprem\" + B + \"state\" + B + \"ops\" + B + \"gate-cwd-override.txt\"\n\n\ndef launcher_cwd():\n    try:\n        with open(LAUNCHER, \"r\", encoding=\"cp1251\", errors=\"replace\") as f:\n            for line in f:\n                s = line.strip()\n                if s.lower().startswith(\"cd /d \"):\n                    return s[6:].strip().strip('\"')\n    except Exception:\n        return \"\"\n    return \"\"\n\n\n@flow(name=\"perpl-vault-gate\")\ndef perpl_vault_gate():\n    lc = launcher_cwd()\n    src = \"launcher\"\n    try:\n        if os.path.exists(OVERRIDE):\n            with open(OVERRIDE, \"r\", encoding=\"ascii\", errors=\"replace\") as f:\n                ov = f.read().strip()\n            if ov:\n                lc = ov\n                src = \"override\"\n    except Exception:\n        pass\n    lcok = bool(lc) and os.path.isdir(lc)\n    txt = \"\"\n    try:\n        p = subprocess.run([NODE, ASI, \"env\", \"--\", NODE, \"-e\", CODE], capture_output=True, timeout=60, cwd=(lc if lcok else None))\n        raw = (p.stdout or b\"\") + (p.stderr or b\"\")\n        txt = raw.decode(\"cp1251\", \"replace\")\n    except Exception as e:\n        txt = \"ERR \" + str(e)\n    low = txt.lower()\n    nosecrets = \"no secrets found\" in low\n    reauth = \"re-authoriz\" in low\n    denied = \"unregistered_binary\" in low or \"sec-403\" in low or \"denied\" in low\n    keylen = 0\n    vaultkey = 0\n    for part in txt.replace(chr(10), \" \").split():\n        if part.startswith(\"KL:\"):\n            seg = part[3:].split(\":\")\n            try:\n                keylen = int(seg[0].strip(\".\"))\n            except Exception:\n                keylen = 0\n            if len(seg) > 2 and seg[1] == \"VN\":\n                try:\n                    vaultkey = int(seg[2].strip(\".\"))\n                except Exception:\n                    vaultkey = 0\n    print(\"GATE_LCDIR src=\" + src + \" ok=\" + str(lcok) + \" dir=\" + (lc or \"none\"))\n    ok = (keylen > 0) and (vaultkey > 0) and (not nosecrets) and (not denied) and lcok\n    verdict = \"OK\" if ok else \"FAIL\"\n    print(\"GATE keylen=\" + str(keylen) + \" nosecrets=\" + str(nosecrets) + \" reauth=\" + str(reauth) + \" denied=\" + str(denied) + \" verdict=\" + verdict + \" vaultkey=\" + str(vaultkey) + \" lcwd=\" + (\"OK\" if lcok else \"MISSING\"))\n    return verdict\n\n\nif __name__ == \"__main__\":\n    perpl_vault_gate()\n"

def sha(p):
    with open(p, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]

@flow(name="perpl-gatepatch")
def perpl_gatepatch():
    ts = time.strftime("%Y%m%d-%H%M%S")
    bak = P + ".bak-" + ts
    shutil.copy2(P, bak)
    print("BACKUP " + bak.split(B)[-1] + " sha=" + sha(bak))
    print("BEFORE sha=" + sha(P))
    with open(P, "w", encoding="ascii", newline=chr(10)) as f:
        f.write(NEW)
    print("AFTER sha=" + sha(P) + " bytes=" + str(len(open(P, "rb").read())))

if __name__ == "__main__":
    perpl_gatepatch()
