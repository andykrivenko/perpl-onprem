import subprocess, os
B = chr(92)
def sh(c, t=45):
    try:
        p = subprocess.run(c, shell=True, capture_output=True, timeout=t)
        o = (p.stdout or b"") + (p.stderr or b"")
        s = o.decode("cp1251", "replace")
    except Exception as e:
        s = "ERR " + str(e)
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())
print("WHOAMI " + sh("whoami"))
print("SID " + sh("whoami /user"))
node = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
js = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
code = "console.log('KEYLEN',(process.env.DEEPSEEK_API_KEY||'').length)"
cmd = '"' + node + '" "' + js + '" env -- "' + node + '" -e "' + code.replace('"', B + '"') + '"'
print("ENVPROBE " + sh(cmd, 60)[:500])
