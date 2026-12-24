import subprocess
from prefect import flow

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-openapi")
def perpl_openapi():
    p = subprocess.run(["curl.exe", "-s", "--max-time", "15", "http://127.0.0.1:8000/api/openapi.json"], capture_output=True, timeout=30)
    t = (p.stdout or b"").decode("utf-8", "replace")
    print("RC " + str(p.returncode) + " LEN " + str(len(t)))
    for k in ["/auth/", "/user", "/register", "/signup", "/token"]:
        idx = 0
        found = []
        while True:
            i = t.find(k, idx)
            if i < 0:
                break
            j = t.rfind('"', 0, i)
            seg = t[i:i + 60]
            if seg not in found:
                found.append(seg)
            idx = i + 1
            if len(found) > 8:
                break
        print("K" + k + " " + san(" | ".join(found))[:400])

if __name__ == "__main__":
    perpl_openapi()
