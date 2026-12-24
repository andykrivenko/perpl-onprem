import http.client, json, os, re, socket, subprocess, time

BASE = r"C:\Perpl_onprem"
NODE = os.path.join(BASE, "releases", "node", "node-v24-test", "x")
NODE = os.path.join(BASE, "releases", "node", "node-v22.24.0-win-x64", "node.exe")
SCRIPT = os.path.join(BASE, "tools", "mcp-limit.js")
POLICY = os.path.join(BASE, "config", "ngrok-policy.yml")
J1 = os.path.join(BASE, "state", "limitguard-test.jsonl")
J2 = os.path.join(BASE, "state", "limitguard-test2.jsonl")
P2 = os.path.join(BASE, "state", "params", "limitguard-test.json")

def say(t):
    print(str(t).encode("ascii", "replace").decode("ascii")[:1200])

token = ""
try:
    with open(POLICY, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    m = re.search(r"Bearer\s+([0-9a-fA-F]{32,})", txt)
    if m:
        token = m.group(1)
except Exception as e:
    say("POLICY ERR " + str(e)[:100])
say("AUTH FOUND " + str(bool(token)))

BODY = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "limitprobe", "version": "0"}}}).encode()

def call(port, path="/mcp", host_header="127.0.0.1:8099"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
    conn.putheader("Host", host_header)
    conn.putheader("Content-Type", "application/json")
    conn.putheader("Accept", "application/json, text/event-stream")
    if token:
        conn.putheader("Authorization", "Bearer " + token)
    conn.putheader("Content-Length", str(len(BODY)))
    conn.endheaders(BODY)
    try:
        r = conn.getresponse()
        data = r.read(400)
        return {"status": r.status, "len": len(data),
                "sid": bool(r.getheader("mcp-session-id")),
                "ctype": (r.getheader("content-type") or "")[:40],
                "head": data[:160].decode("utf-8", "replace")}
    except Exception as e:
        return {"error": str(e)[:160]}
    finally:
        try: conn.close()
        except Exception: pass

def wait_port(port):
    for i in range(60):
        s = socket.socket(); s.settimeout(1)
        try:
            s.connect(("127.0.0.1", port)); s.close(); return True
        except Exception:
            time.sleep(0.5)
        finally:
            try: s.close()
            except Exception: pass
    return False

def start(env_extra):
    e = dict(os.environ); e.update(env_extra)
    return subprocess.Popen([NODE, SCRIPT], env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

def readj(p):
    if not os.path.exists(p): return []
    with open(p, "r", encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip()]

for p in (J1, J2):
    if os.path.exists(p): os.remove(p)

res = {}
proc = start({"LIMIT_LISTEN": "8100", "LIMIT_UPSTREAM_PORT": "8099", "LIMIT_MODE": "count", "LIMIT_JOURNAL": J1})
res["listen_a"] = wait_port(8100)
if res["listen_a"]:
    res["direct"] = call(8099)
    res["proxied"] = call(8100)
    res["proxied2"] = call(8100)
try: proc.terminate(); proc.wait(timeout=10)
except Exception:
    try: proc.kill()
    except Exception: pass

os.makedirs(os.path.dirname(P2), exist_ok=True)
with open(P2, "w", encoding="utf-8") as f:
    json.dump({"limitguard": {"requests_per_minute": 2, "burst": 2, "call_bytes": 1024, "concurrent": 8, "mode": "count"}}, f)

proc2 = start({"LIMIT_LISTEN": "8101", "LIMIT_UPSTREAM_PORT": "8099", "LIMIT_MODE": "count",
               "LIMIT_JOURNAL": J2, "LIMIT_PARAMS": P2})
res["listen_b"] = wait_port(8101)
if res["listen_b"]:
    res["small_calls"] = [call(8101) for i in range(4)]
try: proc2.terminate(); proc2.wait(timeout=10)
except Exception:
    try: proc2.kill()
    except Exception: pass

say(json.dumps(res, ensure_ascii=True)[:3000])
for name, p in (("A", J1), ("B", J2)):
    lines = readj(p)
    say("JOURNAL " + name + " LINES " + str(len(lines)))
    for l in lines[:10]:
        say(l)
print("RC 0")
