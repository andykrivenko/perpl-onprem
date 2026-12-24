import json, urllib.request
r = urllib.request.urlopen("http://127.0.0.1:8000/api/openapi.json", timeout=5)
d = json.loads(r.read().decode("utf-8"))
for p in sorted(d.get("paths", {}).keys()):
    print("P", p[:80])
