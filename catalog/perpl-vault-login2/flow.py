import ctypes, subprocess, time, os
from ctypes import wintypes
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"
NODE = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
ASI = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
CF = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"
k32 = ctypes.windll.kernel32

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

def rec(ch, down, vk):
    b = bytearray(20)
    b[0:2] = (1).to_bytes(2, "little")
    b[4:8] = (1 if down else 0).to_bytes(4, "little")
    b[8:10] = (1).to_bytes(2, "little")
    b[10:12] = vk.to_bytes(2, "little")
    b[14:16] = ord(ch).to_bytes(2, "little")
    return bytes(b)

def line_records(s):
    out = []
    for ch in s:
        out.append(rec(ch, True, 0))
        out.append(rec(ch, False, 0))
    out.append(rec(chr(13), True, 13))
    out.append(rec(chr(13), False, 13))
    return out

def feed(handle, s):
    recs = line_records(s)
    buf = b"".join(recs)
    arr = ctypes.create_string_buffer(buf, len(buf))
    written = wintypes.DWORD(0)
    k32.WriteConsoleInputW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    k32.WriteConsoleInputW(ctypes.c_void_p(handle), ctypes.cast(arr, ctypes.c_void_p), len(recs), ctypes.byref(written))
    return written.value

def wipe():
    if os.path.exists(CF):
        try:
            with open(CF, "r+b") as fh:
                n = len(fh.read())
                fh.seek(0)
                fh.write(b"0" * n)
                fh.flush()
        except Exception:
            pass
        try:
            os.remove(CF)
        except Exception:
            pass
    return not os.path.exists(CF)

@flow(name="perpl-vault-login2")
def perpl_vault_login2():
    if not os.path.exists(CF):
        print("RESULT no-file")
        return "no-file"
    lines = [x for x in open(CF, "rb").read().decode("utf-8", "replace").replace(chr(13), "").split(chr(10)) if x]
    print("CRED lines=" + str(len(lines)))
    if len(lines) < 2:
        print("RESULT bad-file")
        return "bad-file"
    mail = lines[0]
    pwd = lines[1]
    lines = None
    rc = -99
    p = subprocess.Popen([EXE, "login", "--server", "http://127.0.0.1:8000/api"], creationflags=0x00000010)
    time.sleep(2.2)
    attached = 0
    if p.poll() is None:
        k32.FreeConsole()
        attached = k32.AttachConsole(wintypes.DWORD(p.pid))
        if attached:
            k32.CreateFileW.restype = ctypes.c_void_p
            h = k32.CreateFileW("CONIN$", 0x80000000 | 0x40000000, 3, None, 3, 0, None)
            n1 = feed(h, mail)
            time.sleep(1.0)
            n2 = feed(h, pwd)
            print("FEED mail=" + str(n1) + " pass=" + str(n2))
            time.sleep(0.3)
            k32.FreeConsole()
    print("ATTACH " + str(attached))
    mail = None
    pwd = None
    try:
        rc = p.wait(timeout=20)
    except Exception:
        rc = -98
        p.kill()
    print("EXITCODE " + str(rc))
    print("WIPE deleted=" + str(wipe()))
    sp = subprocess.run([EXE, "status"], capture_output=True, timeout=20)
    st = ((sp.stdout or b"") + (sp.stderr or b"")).decode("cp1251", "replace")
    sl = st.lower()
    print("STATUS loggedin_yes=" + str("logged in: yes" in sl) + " auth401=" + str("auth-401" in sl))
    code = "console.log('KL',(process.env.DEEPSEEK_API_KEY||'').length)"
    ep = subprocess.run([NODE, ASI, "env", "--", NODE, "-e", code], capture_output=True, timeout=30)
    et = ((ep.stdout or b"") + (ep.stderr or b"")).decode("cp1251", "replace")
    el = et.lower()
    print("ENV nosecrets=" + str("no secrets found" in el) + " " + san(et)[-140:])
    print("RESULT done rc=" + str(rc))

if __name__ == "__main__":
    perpl_vault_login2()
