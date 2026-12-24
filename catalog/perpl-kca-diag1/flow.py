"""Живой замер процессов, службы и заданий вокруг хранилища. Значения секретов не печатаются."""
import subprocess


def run(cmd, timeout=150):
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                           capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        err = (p.stderr or "").strip()
        return out if out else ("ERR " + err[:300])
    except Exception as e:
        return "EXC " + str(e)[:200]


print("=== PROCS ===")
print(run("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'keychain-auth.exe' -or $_.Name -eq 'agentsecrets.exe' } | ForEach-Object { $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner; 'PID=' + $_.ProcessId + ' NAME=' + $_.Name + ' USER=' + $o.Domain + '_' + $o.User + ' PPID=' + $_.ParentProcessId + ' PATH=' + $_.ExecutablePath }"))

print("=== SYSTEMPROFILE PROCS ===")
print(run("Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '*systemprofile*' } | ForEach-Object { 'PID=' + $_.ProcessId + ' NAME=' + $_.Name + ' PPID=' + $_.ParentProcessId + ' PATH=' + $_.ExecutablePath }"))

print("=== SERVICE ===")
print(run("Get-CimInstance Win32_Service | Where-Object { $_.Name -like '*Keychain*' -or $_.Name -like '*AgentSecrets*' } | ForEach-Object { 'NAME=' + $_.Name + ' STATE=' + $_.State + ' START=' + $_.StartMode + ' AS=' + $_.StartName + ' PATH=' + $_.PathName }"))
print(run("sc.exe qfailure AgentSecretsKeychain"))

print("=== TASKS ===")
print(run("Get-ScheduledTask | Where-Object { $_.TaskName -match 'ecret' -or $_.TaskName -match 'eychain' } | ForEach-Object { 'TASK=' + $_.TaskName + ' STATE=' + $_.State }"))
