from prefect import flow
import subprocess

CMD = r"C:\Perpl_onprem\state\engine-env\drop-extra-dryrun.cmd"


@flow(name="perpl-cmdcheck")
def main() -> None:
    p = subprocess.run(["cmd", "/c", CMD], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("ВЫВОД:")
    print(p.stdout.strip())
    if p.stderr.strip():
        print("ОШИБКИ:")
        print(p.stderr.strip())
    lines = [x for x in p.stdout.splitlines() if x.strip()]
    print("НЕПУСТЫХ СТРОК:", len(lines))
    print("КОД ВОЗВРАТА:", p.returncode)


main()
