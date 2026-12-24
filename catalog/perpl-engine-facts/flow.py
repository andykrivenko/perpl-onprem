import json, os, re, subprocess

def run(cmd, timeout=90):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, shell=False)
        return {"rc": p.returncode, "out": (p.stdout or "")[:3000], "err": (p.stderr or "")[:1500]}
    except Exception as e:
        return {"rc": -1, "out": "", "err": type(e).__name__ + ": " + str(e)[:200]}

def redact(s):
    return re.sub(r"[A-Za-z0-9_\\-]{24,}", "<REDACTED>", s)

res = {}
res["whoami"] = run(["whoami"])
res["as_version"] = run(["agentsecrets", "--version"])
res["as_projects"] = run(["agentsecrets", "project", "list"])
p = r"C:\Perpl_onprem\.agentsecrets\project.json"
try:
    res["project_json_root"] = open(p, encoding="utf-8", errors="replace").read()[:1500]
except Exception as e:
    res["project_json_root"] = "NOTFOUND " + type(e).__name__
ps = "Get-CimInstance Win32_Service | Where-Object { $_.Name -like 'perpl*' -or $_.Name -like 'AgentSecrets*' } | Select-Object Name,State,StartName,StartMode | ConvertTo-Json -Compress"
res["services"] = run(["powershell", "-NoProfile", "-Command", ps], timeout=120)
sp = r"C:\Perpl_onprem\bin\start-opencode.cmd"
try:
    res["start_cmd"] = redact(open(sp, encoding="utf-8", errors="replace").read())[:3500]
except Exception as e:
    res["start_cmd"] = "NOTFOUND " + type(e).__name__
print("FACTS " + json.dumps(res, ensure_ascii=True))
