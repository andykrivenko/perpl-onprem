import os, re, subprocess, time
BS = chr(92)
V = "C:/Perpl_onprem/state/backup/start-opencode.vault.cmd"
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))
if not os.path.exists(V):
    print("NOLAUNCHER")
else:
    t = open(V, encoding="utf-8", errors="replace").read()
    print("LAUNCHER_CHARS=" + str(len(t)))
    for ln in t.splitlines():
        print("  L " + ln.encode("ascii", "replace").decode("ascii")[:100])
    node = None; asi = None
    m = re.search(r'set\s+"?NODE=([^"\r\n]+)', t)
    if m: node = m.group(1).strip()
    m = re.search(r'set\s+"?ASI=([^"\r\n]+)', t)
    if m: asi = m.group(1).strip()
    print("NODE=" + str(node))
    print("ASI=" + str(asi))
    d = "C:/Perpl_onprem/state/engine-env"
    print("ENGDIR=" + str(os.path.isdir(d)))
    if os.path.isdir(d):
        print("ENGFILES=" + ",".join(os.listdir(d))[:140])
    if node and asi:
        env = dict(os.environ)
        env["USERPROFILE"] = "C:" + BS + "Users" + BS + "pplx_svc"
        env["APPDATA"] = env["USERPROFILE"] + BS + "AppData" + BS + "Roaming"
        env["LOCALAPPDATA"] = env["USERPROFILE"] + BS + "AppData" + BS + "Local"
        env["HOME"] = env["USERPROFILE"]
        env["XDG_CONFIG_HOME"] = env["USERPROFILE"] + BS + ".config"
        try:
            r = subprocess.run([node, asi, "env", "--", "cmd", "/c", "echo GATE1-OK"], cwd=d, env=env, capture_output=True, timeout=120)
            out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
            print("RC=" + str(r.returncode))
            print("PROBE=" + (" ".join(out.split())).encode("ascii", "replace").decode("ascii")[:700])
        except Exception as e:
            print("PROBE_ERR=" + str(e).encode("ascii", "replace").decode("ascii")[:200])
