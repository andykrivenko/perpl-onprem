import ctypes, subprocess, time, os
from ctypes import wintypes
from prefect import flow
B = chr(92)
OUT = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "reader-probe.txt"
k32 = ctypes.windll.kernel32
TEST = "Probe-Pass-12345"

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

@flow(name="perpl-reader-probe")
def perpl_reader_probe():
    if os.path.exists(OUT):
        os.remove(OUT)
    script = "$s=Read-Host -AsSecureString 'p';$b=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($s);$p=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($b);$ok=($p -eq '" + TEST + "');[IO.File]::WriteAllText('" + OUT + "', ('LEN=' + $p.Length + ' MATCH=' + $ok))"
    p = subprocess.Popen(["powershell", "-NoProfile", "-Command", script], creationflags=0x00000010)
    print("PID " + str(p.pid))
    time.sleep(2.5)
    print("ALIVE_BEFORE " + str(p.poll() is None))
    if p.poll() is None:
        k32.FreeConsole()
        ok = k32.AttachConsole(wintypes.DWORD(p.pid))
        print("ATTACH " + str(ok))
        if ok:
            k32.CreateFileW.restype = ctypes.c_void_p
            h = k32.CreateFileW("CONIN$", 0x80000000 | 0x40000000, 3, None, 3, 0, None)
            recs = line_records(TEST)
            buf = b"".join(recs)
            arr = ctypes.create_string_buffer(buf, len(buf))
            written = wintypes.DWORD(0)
            k32.WriteConsoleInputW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
            wr = k32.WriteConsoleInputW(ctypes.c_void_p(h), ctypes.cast(arr, ctypes.c_void_p), len(recs), ctypes.byref(written))
            print("WRITE " + str(wr) + " written=" + str(written.value))
            k32.FreeConsole()
    try:
        rc = p.wait(timeout=15)
    except Exception:
        rc = -99
        p.kill()
    print("EXITCODE " + str(rc))
    if os.path.exists(OUT):
        print("RESULT " + open(OUT, "r", encoding="utf-8", errors="replace").read().strip()[:120])
        os.remove(OUT)
    else:
        print("RESULT no-output-file")

if __name__ == "__main__":
    perpl_reader_probe()
