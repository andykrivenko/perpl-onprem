import base64, json, os, subprocess, sys, urllib.request

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CLIDIR = r"C:\Perpl_onprem\releases\agentsecrets-cli"
BASE = "http://127.0.0.1:4096"

def say(t):
    print(t.encode("ascii","replace").decode("ascii")[:1200])

if "--engine" in sys.argv:
    i = sys.argv.index("--engine")
    method, path = sys.argv[i+1], sys.argv[i+2]
    pw = os.environ.get("OPENCODE_SERVER_PASSWORD", "")
    if not pw:
        say("NO SECRET")
        raise SystemExit(0)
    auth = "Basic " + base64.b64encode(("opencode:" + pw).encode()).decode()
    req = urllib.request.Request(BASE + path, method=method, headers={"Authorization": auth})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode()
            say("CODE " + str(resp.status) + " LEN " + str(len(body)))
            say(body[:3000])
    except Exception as e:
        say("ERR " + str(e)[:300])
    raise SystemExit(0)

for path in ["/config", "/provider", "/app"]:
    p = subprocess.run([NODE, ASI, "env", "--", sys.executable, os.path.abspath(__file__), "--engine", "GET", path],
                       cwd=CLIDIR, capture_output=True, text=True, timeout=180)
    say("PATH " + path)
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    say(out[:2500])
print("RC 0")
