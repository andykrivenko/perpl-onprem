import json
import urllib.error
import urllib.request
from prefect import flow

def call(url, method="GET", data=None, headers=None):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read(300)
    except urllib.error.HTTPError as e:
        return e.code, e.read(300)
    except Exception as e:
        return -1, str(e).encode()

@flow
def perpl_chainprobe():
    for url in ["http://127.0.0.1:8099/__limit/health", "http://127.0.0.1:8099/probe", "http://127.0.0.1:8100/probe", "http://127.0.0.1:4096/probe", "http://127.0.0.1:4096/"]:
        c, b = call(url)
        print("R " + url + " code=" + str(c) + " body=" + b.decode("utf-8", "replace").replace(chr(10), " ")[:220])
    c, b = call("http://127.0.0.1:4096/global/health")
    print("R health4096 code=" + str(c) + " body=" + b.decode("utf-8", "replace")[:200])

if __name__ == "__main__":
    perpl_chainprobe()
