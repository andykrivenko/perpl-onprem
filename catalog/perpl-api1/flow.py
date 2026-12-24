import json, urllib.request
for url in ["http://127.0.0.1:8000/openapi.json", "http://127.0.0.1:8000/api/openapi.json"]:
    try:
        r = urllib.request.urlopen(url, timeout=5)
        d = json.loads(r.read().decode("utf-8"))
        paths = list(d.get("paths", {}).keys())
        print("URL", url, "PATHS", len(paths))
        sel = [p for p in paths if ("approv" in p.lower() or "binary" in p.lower() or "request" in p.lower() or "pending" in p.lower())]
        for p in sel[:14]:
            print("P", p[:90])
    except Exception as e:
        print("ERR", url, str(e)[:60])
