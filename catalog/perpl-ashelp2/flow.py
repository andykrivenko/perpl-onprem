import subprocess

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"

def run(args):
    try:
        r = subprocess.run([NODE, ASI] + args, capture_output=True, text=True, errors="replace", timeout=120)
        out = ((r.stdout or "") + (r.stderr or "")).encode("ascii","replace").decode("ascii")
        print("CMD " + " ".join(args) + " rc=" + str(r.returncode))
        for line in out.splitlines()[:40]:
            print("  " + line[:200])
    except Exception as e:
        print("CMD " + " ".join(args) + " EXC " + repr(e).encode("ascii","replace").decode("ascii"))

run(["--help"])
run(["identity","--help"])
run(["agent","--help"])
print("RC 0")
