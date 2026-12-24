import json, os, re, subprocess

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"


def run(args, cwd, timeout=60):
    try:
        p = subprocess.run([NODE, ASI] + args, cwd=cwd, capture_output=True, timeout=timeout, shell=False)
        o = p.stdout.decode("utf-8", "replace")
        return {"rc": p.returncode, "out": re.sub(r"[^ -~]", "", o)[:700]}
    except Exception as ex:
        return {"rc": -1, "out": type(ex).__name__}


def main():
    res = {}
    res["set_help"] = run(["secrets", "set", "--help"], r"C:\Perpl_onprem")
    res["create_help"] = run(["project", "create", "--help"], r"C:\Perpl_onprem")
    res["use_help"] = run(["project", "use", "--help"], r"C:\Perpl_onprem")
    print("HELP " + json.dumps(res, ensure_ascii=True))


if __name__ == "__main__":
    main()
