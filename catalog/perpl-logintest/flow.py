import subprocess
B = chr(92)
node = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
js = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())
p = subprocess.run('"' + node + '" "' + js + '" login', shell=True, capture_output=True, input=b"", timeout=25)
o = (p.stdout or b"") + (p.stderr or b"")
print("SEQ1 login-noinput rc=" + str(p.returncode))
print(san(o.decode("cp1251", "replace"))[:600])
p2 = subprocess.run('"' + node + '" "' + js + '" pull-secrets --help', shell=True, capture_output=True, timeout=30)
o2 = (p2.stdout or b"") + (p2.stderr or b"")
print("SEQ2 pullsecrets rc=" + str(p2.returncode))
print(san(o2.decode("cp1251", "replace"))[:700])
