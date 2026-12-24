import json, os, re, subprocess, sys

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
ROOT = r"C:\Perpl_onprem"
ENG = r"C:\Perpl_onprem\state\engine-env"
KEEP = "DEEPSEEK_API_KEY"
DROP = ["OPENCODE_PASSWORD", "MCP_BEARER", "MCP_PROXY_AUTH_TOKEN", "NGROK_AUTHTOKEN",
        "OPENCODE_SERVER_PASSWORD", "PERPL_ENG_PASSWORD", "PERPL_SVC_PASSWORD", "PPLX_SVC_PASSWORD"]
KNOWN = [KEEP] + DROP


def run(args, cwd, timeout=180, inp=None):
    try:
        p = subprocess.run([NODE, ASI] + args, cwd=cwd, capture_output=True, timeout=timeout,
                           shell=False, input=inp)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except Exception as ex:
        return -1, "", type(ex).__name__ + ": " + str(ex)[:200]


def envs(cwd):
    rc, out, err = run(["environment", "list"], cwd)
    rows = []
    for ln in out.splitlines():
        m = re.search(r"^\s+([a-z]+)\s+(\d+)\s+secrets?", ln)
        if m:
            rows.append({"env": m.group(1), "n": int(m.group(2)), "active": "active" in ln})
    return rows


def keys(cwd):
    rc, out, err = run(["secrets", "list"], cwd)
    return rc, sorted(set(re.findall(r"\b[A-Z][A-Z0-9_]{5,}\b", out)) & set(KNOWN))


def child():
    print("CHILD " + json.dumps({n: bool(os.environ.get(n)) for n in KNOWN}, ensure_ascii=True))


def main():
    res = {}
    rows = envs(ENG)
    res["start_engine"] = rows
    prod = [r for r in rows if r["env"] == "production"]
    dev = [r for r in rows if r["env"] == "development"]
    if not prod or not prod[0]["active"] or prod[0]["n"] != 9 or not dev or dev[0]["n"] != 9:
        res["result"] = "ABORT unexpected counts or active env"
        print("SCOPE3 " + json.dumps(res, ensure_ascii=True))
        return
    steps = []
    for k in DROP:
        rc, out, err = run(["secrets", "delete", k], ENG, inp=b"y\n")
        rc2, names = keys(ENG)
        steps.append({"key": k, "rc": rc, "left": len(names), "has_keep": KEEP in names,
                      "err": re.sub(r"[^ -~]", ".", err)[-80:]})
        if not names or KEEP not in names:
            steps[-1]["abort"] = True
            break
    res["delete_steps"] = steps
    res["end_engine"] = envs(ENG)
    res["end_root"] = envs(ROOT)
    res["end_keys"] = keys(ENG)[1]
    rc, out, err = run(["env", "--", sys.executable, os.path.abspath(__file__), "--child"], ENG)
    line = [x for x in out.splitlines() if x.startswith("CHILD ")]
    res["child_env"] = json.loads(line[0][6:]) if line else {"error": re.sub(r"[^ -~]", ".", (err or out))[-200:]}
    print("SCOPE3 " + json.dumps(res, ensure_ascii=True))


if __name__ == "__main__":
    child() if "--child" in sys.argv else main()
