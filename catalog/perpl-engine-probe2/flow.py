import urllib.request, urllib.error
r = urllib.request.urlopen("http://127.0.0.1:4096/", timeout=3)
b = r.read()
t = b.decode("utf-8", "replace")
print("LEN=" + str(len(t)) + " CT=" + str(r.headers.get("Content-Type")))
print("HEAD=" + repr(t[:260]))
print("TITLE=" + repr(t[t.find("<title"):t.find("</title>")+8]))
for p in ["/openapi.json", "/global/config", "/api/health"]:
    try:
        q = urllib.request.urlopen("http://127.0.0.1:4096" + p, timeout=3)
        print(p + " CODE=" + str(q.status))
    except urllib.error.HTTPError as e:
        print(p + " CODE=" + str(e.code))
    except Exception as e:
        print(p + " ERR=" + type(e).__name__)
