import urllib.request
import urllib.error
from prefect import flow

PORTS = ["8000", "8100", "4200", "8702", "60604", "4096"]
PATHS = ["/health", "/v1/models"]

def probe(port, path):
    url = "http://127.0.0.1:" + port + path
    try:
        with urllib.request.urlopen(url, timeout=4) as r:
            body = r.read(60)
            return str(r.status) + " " + body[:40].decode("utf-8", "replace").replace(chr(10), " ")
    except urllib.error.HTTPError as e:
        return str(e.code)
    except Exception as e:
        return type(e).__name__[:12]

@flow
def perpl_t5o():
    for p in PORTS:
        row = p
        for pa in PATHS:
            row += " | " + pa + "=" + probe(p, pa)
        print("R " + row[:110].encode("ascii", "replace").decode("ascii"))

if __name__ == "__main__":
    perpl_t5o()
