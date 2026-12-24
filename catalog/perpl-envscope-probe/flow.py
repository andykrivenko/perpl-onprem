import json, os, subprocess, sys, tempfile

NAMES = ["DEEPSEEK_API_KEY", "OPENCODE_SERVER_PASSWORD", "OPENCODE_PASSWORD", "MCP_PROXY_AUTH_TOKEN",
         "MCP_BEARER", "NGROK_AUTHTOKEN", "PERPLEXITY_API_KEY", "PERPL_SVC_PASSWORD",
         "PERPL_ENG_PASSWORD", "PPLX_SVC_PASSWORD"]
NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
AS_BIN = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
OPENCODE = r"C:\Perpl_onprem\releases\opencode\opencode.exe"
SVC = r"C:\Users\pplx_svc"


def run(cmd, cwd=None, env=None, timeout=90):
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
                           shell=False, errors="replace")
        return {"rc": p.returncode, "out": (p.stdout or "")[:1200], "err": (p.stderr or "")[:600]}
    except Exception as e:
        return {"rc": -1, "out": "", "err": type(e).__name__ + ": " + str(e)[:200]}


def child():
    present = [n for n in NAMES if os.environ.get(n)]
    print("CHILD names=" + ",".join(present))


def clean_env():
    e = {k: v for k, v in os.environ.items() if k not in NAMES}
    e["USERPROFILE"] = SVC
    e["HOME"] = SVC
    e["APPDATA"] = SVC + r"\AppData\Roaming"
    e["LOCALAPPDATA"] = SVC + r"\AppData\Local"
    return e


def main():
    res = {}
    e = clean_env()
    tmp = tempfile.mkdtemp(prefix="asenvexp")
    tail = ["env", "--", sys.executable, os.path.abspath(__file__), "--child"]
    for label, cwd in (("root", r"C:\Perpl_onprem"), ("ascli", r"C:\Perpl_onprem\state\ascli"), ("temp", tmp)):
        res["scope_" + label] = run([AS_BIN] + tail, cwd=cwd, env=e)
    res["project_help"] = run([AS_BIN, "project", "--help"], cwd=r"C:\Perpl_onprem", env=e)
    res["env_list"] = run([AS_BIN, "environment", "list"], cwd=r"C:\Perpl_onprem", env=e)
    res["opencode_serve_help"] = run([OPENCODE, "serve", "--help"], cwd=r"C:\Perpl_onprem", timeout=60)
    res["groups"] = run(["whoami", "/groups"], timeout=60)
    res["groups"]["out"] = "|".join([ln.split("|")[0].strip() for ln in res["groups"]["out"].splitlines() if ln.strip()][:40])
    res["sched"] = run(["schtasks", "/query", "/fo", "csv", "/nh"], timeout=60)
    lines = [ln for ln in res["sched"]["out"].splitlines() if "perpl" in ln.lower() or "opencode" in ln.lower()]
    res["sched"] = {"rc": res["sched"]["rc"], "tasks": lines[:15]}
    print("PROBE2 " + json.dumps(res, ensure_ascii=True))


if __name__ == "__main__":
    child() if "--child" in sys.argv else main()
