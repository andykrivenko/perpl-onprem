"""Optional ngrok MCP ingress — gating logic.

ngrok is only for MCP, never remote administration, never a direct shell.
It stays DISABLED unless ALL of:
  1. the owner explicitly opted in (apply_ngrok),
  2. the ngrok authtoken secret is set,
  3. the MCP Bearer secret is set,
  4. the APPLIED opencode config actually denies shell/execute
     (verified from the config file, NOT from a boolean flag).

`config_restricts_tools` parses the applied config and checks the permissions
for a deny on both `shell` and `execute`.
"""
from __future__ import annotations

import json


def config_restricts_tools(config_text: str) -> bool:
    """True only if the applied config denies both shell and execute."""
    try:
        data = json.loads(_strip_comments(config_text))
    except ValueError:
        return False
    perms = data.get("permissions", [])
    denied = {p.get("action") for p in perms if isinstance(p, dict)
              and p.get("effect") == "deny"}
    # shell/execute must be present and denied
    return "shell" in denied and "execute" in denied


def _strip_comments(text: str) -> str:
    """Best-effort JSONC -> JSON (line + block comments outside strings)."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = False
    while i < n:
        ch, nxt = text[i], text[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(ch)
            if ch == "\\" and nxt:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def ngrok_enabled(apply_ngrok: bool, has_mcp_bearer: bool, has_authtoken: bool,
                  config_text: str = "") -> tuple[bool, str]:
    if not apply_ngrok:
        return False, "ngrok not opted in"
    if not has_authtoken:
        return False, "ngrok authtoken not set (separate protected input required)"
    if not has_mcp_bearer:
        return False, "MCP Bearer not set (separate protected input required)"
    if not config_restricts_tools(config_text):
        return False, "applied config does not restrict shell/execute"
    return True, ""


POLICY_TEMPLATE = (
    "on_http_request:\n"
    "  - expressions:\n"
    "      - \"!hasReqHeader('Authorization') || "
    "getReqHeader('Authorization')[0] != 'Bearer {{MCP_BEARER}}'\"\n"
    "    actions:\n"
    "      - type: deny\n"
    "        config:\n"
    "          status_code: 401\n"
)


def render_ngrok_policy(bearer: str) -> str:
    """Render the ngrok policy with the bearer injected in memory only."""
    return POLICY_TEMPLATE.replace("{{MCP_BEARER}}", bearer)


def policy_template_has_no_secret() -> bool:
    """The shipped template must never contain a real token."""
    return "{{MCP_BEARER}}" in POLICY_TEMPLATE and "YOUR_TOKEN" not in POLICY_TEMPLATE
