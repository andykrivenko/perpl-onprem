import subprocess, json
from prefect import flow

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-probeschema")
def perpl_probeschema():
    p = subprocess.run(["curl.exe", "-s", "--max-time", "15", "http://127.0.0.1:8000/api/openapi.json"], capture_output=True, timeout=30)
    t = (p.stdout or b"").decode("utf-8", "replace")
    try:
        d = json.loads(t)
    except Exception as e:
        print("JSONERR " + str(e)[:80])
        return
    paths = d.get("paths", {})
    for k in list(paths.keys()):
        if "probe" in k:
            print("PATH " + k)
            print("SPEC " + san(json.dumps(paths[k]))[:500])
    comps = d.get("components", {}).get("schemas", {})
    for name in list(comps.keys()):
        if "robe" in name:
            print("SCHEMA " + name + " " + san(json.dumps(comps[name]))[:300])

if __name__ == "__main__":
    perpl_probeschema()
