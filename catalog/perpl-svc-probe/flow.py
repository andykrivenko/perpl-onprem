import json, os, subprocess, sys

AS_BIN = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
NSSM = r"C:\Perpl_onprem\tools\nssm.exe"
SVC = r"C:\Users\pplx_svc"


def ps(script, timeout=90):
    cmd = ["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; " + script]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, shell=False)
        return {"rc": p.returncode, "out": p.stdout.decode("utf-8", "replace")[:1500], "err": p.stderr.decode("utf-8", "replace")[:400]}
    except Exception as e:
        return {"rc": -1, "out": "", "err": type(e).__name__ + ": " + str(e)[:200]}


def run(cmd, cwd=None, env=None, timeout=60):
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, timeout=timeout, shell=False)
        return {"rc": p.returncode, "out": p.stdout.decode("utf-8", "replace")[:1500], "err": p.stderr.decode("utf-8", "replace")[:600]}
    except Exception as e:
        return {"rc": -1, "out": "", "err": type(e).__name__ + ": " + str(e)[:200]}


def main():
    e = dict(os.environ)
    e.update(USERPROFILE=SVC, HOME=SVC, APPDATA=SVC + r"\AppData\Roaming", LOCALAPPDATA=SVC + r"\AppData\Local")
    res = {}
    res["svc_qc"] = ps("sc.exe qc perpl-engine")
    res["svc_start_probe"] = ps("sc.exe start perpl-engine")
    res["nssm_app"] = run([NSSM, "get", "perpl-engine", "Application"])
    res["nssm_dir"] = run([NSSM, "get", "perpl-engine", "AppDirectory"])
    res["env_help"] = run([AS_BIN, "environment", "--help"], cwd=r"C:\Perpl_onprem", env=e)
    res["secrets_help"] = run([AS_BIN, "secrets", "--help"], cwd=r"C:\Perpl_onprem", env=e)
    res["tasks"] = ps("schtasks.exe /query /fo csv /nh | Select-String -Pattern 'perpl' | ForEach-Object { ($_.Line -split '","')[0] }")
    print("PROBE3 " + json.dumps(res, ensure_ascii=True))


if __name__ == "__main__":
    main()

