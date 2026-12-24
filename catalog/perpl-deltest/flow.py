import json, os, re, subprocess

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
ENG = r"C:\Perpl_onprem\state\engine-env"


def run(args, cwd, timeout=120, inp=None):
    try:
        p = subprocess.run([NODE, ASI] + args, cwd=cwd, capture_output=True, timeout=timeout,
                           shell=False, input=inp)
        o = p.stdout.decode("utf-8", "replace")
        e = p.stderr.decode("utf-8", "replace")
        return {"rc": p.returncode, "out": re.sub(r"[^ -~]", "", o)[:1500], "err": re.sub(r"[^ -~]", "", e)[:400]}
    except Exception as ex:
        return {"rc": -1, "out": "", "err": type(ex).__name__ + ": " + str(ex)[:200]}


def main():
    res = {}
    res["list_cols"] = run(["secrets", "list", "--remote"], ENG)
    res["list_cols"]["out"] = re.sub(r"\s+", " ", res["list_cols"]["out"])[:500]
    res["delete_one"] = run(["secrets", "delete", "OPENCODE_PASSWORD"], ENG, inp=b"y\n")
    res["list_after"] = run(["secrets", "list"], ENG)
    res["list_after"]["out"] = re.sub(r"\s+", " ", res["list_after"]["out"])[:500]
    print("DEL2 " + json.dumps(res, ensure_ascii=True))


if __name__ == "__main__":
    main()
