import os
from prefect import flow

SENSITIVE = ("KEY", "PASSWORD", "TOKEN", "SECRET")


def masked(path):
    print("== FILE " + path)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for num, line in enumerate(fh, 1):
                up = line.upper()
                if any(s in up for s in SENSITIVE):
                    print("  " + str(num) + ": <hidden line, " + str(len(line.strip())) + " chars>")
                else:
                    print("  " + str(num) + ": " + line.rstrip())
    except OSError as exc:
        print("  NOT READABLE: " + str(exc))


def listing(path):
    print("== DIR " + path)
    try:
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            kind = "DIR" if os.path.isdir(full) else str(os.path.getsize(full)) + "b"
            print("  " + name + "  " + kind)
    except OSError as exc:
        print("  NOT READABLE: " + str(exc))


@flow(name="perpl-cfgloc")
def main() -> None:
    base = r"C:\Users\pplx_svc\.config\opencode"
    listing(base)
    for name in ("opencode.jsonc", "opencode.json", "config.json"):
        p = os.path.join(base, name)
        if os.path.exists(p):
            masked(p)
    listing(r"C:\Perpl_onprem\config")
    print("DONE")


main()
