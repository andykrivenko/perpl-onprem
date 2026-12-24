"""Служба хранилища: состояние, настройки восстановления, задания."""
import subprocess


def run(cmd, timeout=120):
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                           capture_output=True, text=True, timeout=timeout)
        o = (p.stdout or "").strip()
        e = (p.stderr or "").strip()
        return o if o else ("ERR " + e[:200])
    except Exception as ex:
        return "EXC " + str(ex)[:150]

print("SVC:")
print(run("Get-CimInstance Win32_Service | Where-Object { $_.Name -like '*Keychain*' } | ForEach-Object { 'NAME=' + $_.Name + ' STATE=' + $_.State + ' START=' + $_.StartMode + ' AS=' + $_.StartName }"))
print("FAILURE:")
print(run("sc.exe qfailure AgentSecretsKeychain"))
print("TASKS:")
print(run("Get-ScheduledTask | Where-Object { $_.TaskName -match 'ecret' -or $_.TaskName -match 'eychain' } | ForEach-Object { 'TASK=' + $_.TaskName + ' STATE=' + $_.State }"))