import subprocess
from prefect import flow

PS = r"C:\Perpl_onprem\state\ops\operator-engine-switch.ps1"
GUARD = r"C:\Perpl_onprem\state\ops\engine-switch-guard.cmd"
CHECK = "$e=$null;$t=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('" + PS + "',[ref]$t,[ref]$e);Write-Output ('ERRS=' + $e.Count);$e | ForEach-Object { Write-Output ('ERR ' + $_.Extent.StartLineNumber + ' ' + $_.Message) }"


@flow(name="perpl-pscheck")
def main() -> None:
    p = subprocess.run(["powershell", "-NoProfile", "-Command", CHECK], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=120)
    print("PSCHECK rc=" + str(p.returncode))
    print(((p.stdout or "") + (p.stderr or "")).encode("ascii", "replace").decode("ascii")[:1500])
    with open(GUARD, "r", encoding="utf-8", errors="replace") as fh:
        for num, line in enumerate(fh, 1):
            if "portfree" in line or "portbusy" in line or "4096 free" in line or "errorlevel" in line:
                print(str(num) + ": " + line.rstrip().encode("ascii", "replace").decode("ascii"))
    print("DONE")


main()
