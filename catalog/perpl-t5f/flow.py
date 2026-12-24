import winreg
from prefect import flow

@flow
def perpl_t5f():
    key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services")
    n = 0
    names = []
    while True:
        try:
            nm = winreg.EnumKey(key, n)
        except OSError:
            break
        n += 1
        low = nm.lower()
        if "perpl" in low:
            names.append(nm)
    print("SN " + str(len(names)))
    for nm in names:
        try:
            k2 = winreg.OpenKey(key, nm)
            img, _ = winreg.QueryValueEx(k2, "ImagePath")
        except Exception:
            img = "?"
        print("S " + nm[:26] + " " + str(img)[:70])

if __name__ == "__main__":
    perpl_t5f()
