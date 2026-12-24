import os
from prefect import flow
B = chr(92)
CF = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred.tmp"

@flow(name="perpl-credwipe")
def perpl_credwipe():
    if not os.path.exists(CF):
        print("RESULT already-absent")
        return "absent"
    try:
        with open(CF, "r+b") as fh:
            n = len(fh.read())
            fh.seek(0)
            fh.write(b"0" * n)
            fh.flush()
    except Exception as e:
        print("WIPE ERR " + str(e)[:60])
    try:
        os.remove(CF)
    except Exception as e:
        print("DEL ERR " + str(e)[:60])
    print("RESULT deleted=" + str(not os.path.exists(CF)))

if __name__ == "__main__":
    perpl_credwipe()
