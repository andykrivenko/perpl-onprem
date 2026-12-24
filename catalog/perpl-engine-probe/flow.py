import urllib.request, urllib.error
paths = ["/", "/app", "/doc", "/openapi.json", "/config", "/session", "/health", "/global/health", "/mcp"]
for p in paths:
    try:
        r = urllib.request.urlopen("http://127.0.0.1:4096" + p, timeout=3)
        b = r.read(80)
        print(p + " CODE=" + str(r.status) + " BODY=" + repr(b[:80]))
    except urllib.error.HTTPError as e:
        print(p + " CODE=" + str(e.code))
    except Exception as e:
        print(p + " ERR=" + type(e).__name__)
