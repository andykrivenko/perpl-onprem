import subprocess
B = chr(92)
node = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
js = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())
data = b"probe.invalid@example.invalid" + bytes([10]) + b"not-a-real-password" + bytes([10])
try:
    p = subprocess.run('"' + node + '" "' + js + '" login', shell=True, capture_output=True, input=data, timeout=30)
    o = (p.stdout or b"") + (p.stderr or b"")
    print("SEQ1 two-line stdin rc=" + str(p.returncode))
    print(san(o.decode("cp1251", "replace"))[:500])
except Exception as e:
    print("SEQ1 ERR " + str(e)[:120])
