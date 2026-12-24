import subprocess
B = chr(92)
node = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
js = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
def run1(args):
    p = subprocess.run('"' + node + '" "' + js + '" ' + args, shell=True, capture_output=True)
    o = (p.stdout or b"") + (p.stderr or b"")
    s = o.decode("cp1251", "replace")
    s = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
    return s.strip()[:1100]
print("=== SEQ1 root help")
print(run1("--help"))
print("=== SEQ2 login help")
print(run1("login --help"))
