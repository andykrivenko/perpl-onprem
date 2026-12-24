import ctypes, subprocess, time, os
from ctypes import wintypes
from prefect import flow
B = chr(92)
EXE = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets" + B + "bin" + B + "agentsecrets.exe_3.4.0"
k32 = ctypes.windll.kernel32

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

@flow(name="perpl-console-probe")
def perpl_console_probe():
    args = [EXE, "login", "--server", "http://127.0.0.1:8000/api"]
    p = subprocess.Popen(args, creationflags=0x00000010)
    print("PID " + str(p.pid))
    time.sleep(1.2)
    print("ALIVE_BEFORE " + str(p.poll() is None))
    if p.poll() is None:
        k32.FreeConsole()
        ok = k32.AttachConsole(wintypes.DWORD(p.pid))
        print("ATTACH " + str(ok))
        if ok:
            k32.CreateFileW.restype = ctypes.c_void_p
            h = k32.CreateFileW("CONIN$", 0x80000000 | 0x40000000, 3, None, 3, 0, None)
            print("CONIN " + str(h is not None and h != 18446744073709551615))
            recs = line_records("probe-bad-email-no-at") + line_records("placeholder")
            buf = b"".join(recs)
            arr = ctypes.create_string_buffer(buf, len(buf))
            written = wintypes.DWORD(0)
            k32.WriteConsoleInputW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
            wr = k32.WriteConsoleInputW(ctypes.c_void_p(h), ctypes.cast(arr, ctypes.c_void_p), len(recs), ctypes.byref(written))
            print("WRITE " + str(wr) + " written=" + str(written.value) + " of=" + str(len(recs)))
            k32.FreeConsole()
    try:
        rc = p.wait(timeout=18)
    except Exception:
        rc = -99
        p.kill()
    print("EXITCODE " + str(rc))

if __name__ == "__main__":
    perpl_console_probe()
