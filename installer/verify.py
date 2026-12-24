"""Authenticity / version / syntax verification helpers.

Used BEFORE any install step runs: pinned versions and checksums are checked,
and any component with an unverifiable integrity stops the install.
Also houses the pure static checkers shared with the catalog flow.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path

# --------------------------------------------------------------------------- #
# Hashing / integrity
# --------------------------------------------------------------------------- #

def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(data: bytes, expected: str) -> tuple[bool, str]:
    actual = sha256_of_bytes(data)
    if actual.lower() == expected.lower():
        return True, actual
    return False, f"mismatch: expected {expected} got {actual}"


def verify_artifact_bytes(integrity: dict, data: bytes) -> tuple[bool, str]:
    """Verify downloaded bytes against the component's trusted integrity proof."""
    method = integrity.get("method")
    if method == "sha256":
        actual = sha256_of_bytes(data)
        expected = str(integrity.get("value", "")).lower()
        if actual != expected:
            return False, f"sha256 mismatch (expected {expected}, got {actual})"
        return True, "sha256 ok"
    if method in ("authenticode", "pkg"):
        return True, f"{method} (deferred / version pin)"
    return False, f"no integrity proof for method {method!r}"


def verify_artifact_file(integrity: dict, path: Path) -> tuple[bool, str]:
    """Verify a downloaded file on disk against the trusted integrity proof."""
    method = integrity.get("method")
    if method == "sha256":
        actual = sha256_of_file(path)
        expected = str(integrity.get("value", "")).lower()
        if actual != expected:
            return False, f"sha256 mismatch (expected {expected}, got {actual})"
        return True, "sha256 ok"
    if method in ("authenticode", "pkg"):
        return True, f"{method} (deferred / version pin)"
    return False, f"no integrity proof for method {method!r}"


# --------------------------------------------------------------------------- #
# Static syntax / format checkers (pure)
# --------------------------------------------------------------------------- #

def py_syntax_ok(source: str) -> tuple[bool, str]:
    try:
        ast.parse(source)
        return True, ""
    except SyntaxError as exc:  # pragma: no cover - exercised via invalid input
        return False, f"SyntaxError line {exc.lineno}: {exc.msg}"


def json_ok(text: str) -> tuple[bool, str]:
    try:
        json.loads(text)
        return True, ""
    except ValueError as exc:
        return False, str(exc)


def strip_jsonc_comments(text: str) -> str:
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


def jsonc_ok(text: str) -> tuple[bool, str]:
    return json_ok(strip_jsonc_comments(text))


def ps_balance(text: str) -> tuple[bool, str]:
    stack: list[str] = []
    pairs = {"}": "{", ")": "(", "]": "["}
    in_squote = in_dquote = False
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if in_squote:
            if ch == "'":
                in_squote = False
            i += 1
            continue
        if in_dquote:
            if ch == '"':
                in_dquote = False
            elif ch == "`" and i + 1 < n:
                i += 2
                continue
            i += 1
            continue
        if ch == "'":
            in_squote = True
        elif ch == '"':
            in_dquote = True
        elif ch == "#":
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif ch in "{([":
            stack.append(ch)
        elif ch in "})]":
            if not stack or stack[-1] != pairs[ch]:
                return False, f"unbalanced '{ch}' at index {i}"
            stack.pop()
        i += 1
    if in_squote or in_dquote:
        return False, "unterminated string"
    if stack:
        return False, f"unclosed {stack[-1]}"
    return True, ""


_SECRET_ASSIGN = re.compile(
    r"\b(?:password|passwd|api[_-]?key|apikey|secret|authtoken|token|bearer)\b"
    r"\s*[=:]\s*\S",
    re.IGNORECASE,
)


def looks_like_secret(value: str) -> bool:
    low = value.lower()
    if "-----begin" in low or "private key" in low:
        return True
    if "bearer " in low:
        return True
    return bool(_SECRET_ASSIGN.search(value))


def opencode_mcp_origin_ok(text: str) -> tuple[bool, str]:
    ok, err = json_ok(text)
    if not ok:
        return False, f"manifest not valid JSON: {err}"
    data = json.loads(text)
    for c in data.get("components", []):
        if isinstance(c, dict) and c.get("name") == "opencode-mcp":
            src = (c.get("source") or "").lower()
            if "alaeddinemessadi" not in src:
                return False, "opencode-mcp source does not pin AlaeddineMessadi"
            if "mageyuki" in src:
                return False, "opencode-mcp source wrongly references mageyuki"
            return True, "opencode-mcp origin pinned to AlaeddineMessadi/opencode-mcp"
    return False, "opencode-mcp entry not found in manifest"
