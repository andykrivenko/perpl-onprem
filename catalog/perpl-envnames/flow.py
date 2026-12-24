import subprocess
from prefect import flow

NODE = "C:/Perpl_onprem/releases/node/node-v22.24.0-win-x64/node.exe"
ASI = "C:/Perpl_onprem/releases/agentsecrets-cli/node_modules/@the-17/agentsecrets/bin/agentsecrets.js"
SCRIPT = "const k=Object.keys(process.env).filter(n=>/BASE|URL|HOST|8000|OPENAI|MODEL|PROVIDER|MCP|ENDPOINT/i.test(n));console.log('NAMES '+k.length+' '+k.join('|'));console.log('TOTAL '+Object.keys(process.env).length);"

@flow
def perpl_envnames():
    try:
        r = subprocess.run([NODE, ASI, "env", "--", NODE, "-e", SCRIPT], capture_output=True, text=True, timeout=60, errors="replace")
        out = (r.stdout or "").strip()
        for ln in out.splitlines()[:6]:
            print("O " + ln[:200].encode("ascii", "replace").decode("ascii"))
        print("RC " + str(r.returncode))
        err = (r.stderr or "").strip()
        if err:
            print("E " + err[:100].encode("ascii", "replace").decode("ascii"))
    except Exception as e:
        print("ERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_envnames()
