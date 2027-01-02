"""Проверка ключей: хранилище против окружения. Значения и отпечатки не печатаются."""
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
import winreg

from prefect import flow

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
CLIDIR = r"C:\Perpl_onprem\releases\agentsecrets-cli"
NODE_PROFILE = r"C:\Perpl_onprem\state\perpl-profil-uzla.json"
PROFILELIST = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList"
# Служба, чья учётка владеет сессией хранилища: под ней идут Postgres, Api и
# Opaque, и её профиль нужен CLI. Имя службы, а не имя учётки: имя папки
# профиля и имя учётки — разные вещи (урок D9).
SERVICE = "AgentSecretsApi"


def service_profile(state_file=NODE_PROFILE, service=SERVICE):
    """Каталог профиля служебной учётки хранилища из ProfileList по SID.

    Причина (D92, урок D9): Windows держит фактический каталог профиля в
    ProfileList по SID, а повторная установка даёт суффиксное имя
    (pplx_svc.FOK-AI), поэтому C:\\Users\\<имя> — догадка, и зашитый путь после
    переустановки смотрит в старый профиль. SID берётся из профиля узла
    (state\\perpl-profil-uzla.json) по имени службы, путь — из ProfileList по
    этому SID, значение разворачивается переменными среды: ProfileImagePath
    бывает REG_EXPAND_SZ.

    Возвращается пара (путь, источник). Источник нужен отчёту пробы: profilelist
    значит путь взят из ProfileList, process — записи нет и взят профиль текущего
    процесса; второе верно только когда процесс идёт под самой служебной учёткой,
    поэтому источник печатается, а не угадывается молча.
    """
    sid = ""
    try:
        with open(state_file, encoding="utf-8") as handle:
            doc = json.load(handle)
        for row in doc.get("service_map") or []:
            if str(row.get("service_name")) == service:
                sid = str(row.get("account_sid") or "")
                break
    except (OSError, ValueError, AttributeError):
        sid = ""
    if sid:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PROFILELIST + "\\" + sid) as key:
                raw = str(winreg.QueryValueEx(key, "ProfileImagePath")[0])
            return os.path.expandvars(raw), "profilelist"
        except OSError:
            pass
    return os.environ.get("USERPROFILE", ""), "process"


SVC, PROFILE_SOURCE = service_profile()
ROOT_BIN = r"C:\Perpl_onprem\bin\agentsecrets.exe_3.4.0"
PROFILE_BIN = SVC + r"\.agentsecrets\bin\agentsecrets.exe_3.4.0"
# FOK keeps the CLI in <Root>\bin; laptop_2 keeps it in the service profile.
# Both are tried in that order, and the FOK path is returned when neither exists.
AS_BIN = ROOT_BIN if os.path.exists(ROOT_BIN) else (PROFILE_BIN if os.path.exists(PROFILE_BIN) else ROOT_BIN)
ASCLI = r"C:\Perpl_onprem\state\ascli"
NAMES = ["DEEPSEEK_API_KEY", "OPENCODE_SERVER_PASSWORD", "OPENCODE_PASSWORD", "MCP_PROXY_AUTH_TOKEN",
         "MCP_BEARER", "NGROK_AUTHTOKEN", "PERPLEXITY_API_KEY", "PERPL_SVC_PASSWORD",
         "PERPL_ENG_PASSWORD", "PPLX_SVC_PASSWORD"]


def h(v):
    return hashlib.sha256(v.strip().encode()).hexdigest() if v else ""


def machine(name):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment") as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return ""


def deepseek(key):
    if not key:
        return "no_key"
    req = urllib.request.Request("https://api.deepseek.com/models",
                                 headers={"Authorization": "Bearer " + key.strip()})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return "http_%d" % r.status
    except Exception as e:
        return "http_%s" % (getattr(e, "code", None) or type(e).__name__)


def child():
    rows = {}
    for n in NAMES:
        v = h(os.environ.get(n, "")) if os.environ.get("KP_CLEAN") else ""
        m, p = os.environ.get("KP_M_" + n, ""), os.environ.get("KP_P_" + n, "")
        rows[n] = {"vault": bool(v), "machine_env": bool(m), "process_env": bool(p),
                   "vault_eq_machine": (v == m) if v and m else None,
                   "vault_eq_process": (v == p) if v and p else None}
    print("KEYPROBE " + json.dumps({"rows": rows, "deepseek_vault": deepseek(os.environ.get("DEEPSEEK_API_KEY", ""))}))


def main():
    env = dict(os.environ)
    for n in NAMES:
        env["KP_M_" + n] = h(machine(n))
        env["KP_P_" + n] = h(os.environ.get(n, ""))
        env.pop(n, None)
    env["KP_CLEAN"] = "1"
    print("DEEPSEEK_MACHINE " + deepseek(machine("DEEPSEEK_API_KEY")))
    print("DEEPSEEK_PROCESS " + deepseek(os.environ.get("DEEPSEEK_API_KEY", "")))
    print("USER " + os.environ.get("USERNAME", "?"))
    # Источник профиля виден отчёту: profilelist — путь из ProfileList по SID
    # службы, process — записи нет и взят профиль текущего процесса (D92).
    print("PROFILE_SOURCE " + PROFILE_SOURCE + " " + SVC)
    svc = dict(env)
    svc.update(USERPROFILE=SVC, HOME=SVC, APPDATA=SVC + r"\AppData\Roaming", LOCALAPPDATA=SVC + r"\AppData\Local")
    tail = ["env", "--", sys.executable, os.path.abspath(__file__), "--child"]
    for label, cmd, cwd, e in (("bin", [AS_BIN], ASCLI, svc), ("node", [NODE, ASI], CLIDIR, env)):
        try:
            r = subprocess.run(cmd + tail, cwd=cwd, env=e, capture_output=True, text=True, errors="replace", timeout=120)
            hit = [x for x in r.stdout.splitlines() if x.startswith("KEYPROBE ")]
            print("AS_ENV " + label + " rc=" + str(r.returncode) + " ok=" + str(bool(hit)))
            print(hit[0] if hit else "NOTE " + (r.stderr or r.stdout)[-300:].replace("\n", " "))
        except Exception as ex:
            print("AS_ENV " + label + " " + type(ex).__name__)


@flow(name="perpl-key-probe")
def perpl_key_probe_flow():
    main()


if __name__ == "__main__":
    child() if "--child" in sys.argv else main()
