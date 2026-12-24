"""Installer state: journal, idempotency, resume, rollback (data-preserving).

The journal records one entry per completed step (id, version, status, detail).
Re-run skips steps already completed for the same version (idempotent).
On failure, a rollback plan lists completed steps in reverse order; rollback
only reverts releases/state, NEVER the protected `data/` tree.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .layout import PROTECTED_TOP_DIRS

Journal = dict  # {step_id: {"status": str, "version": str, "detail": str, "ts": str}}


def empty_journal() -> Journal:
    return {}


def load_journal(path: Path) -> Journal:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("steps", {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_journal(path: Path, journal: Journal) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"steps": journal}, ensure_ascii=False, indent=2)
    # atomic write: temp file in same dir + os.replace
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def is_done(journal: Journal, step_id: str, version: str) -> bool:
    e = journal.get(step_id)
    return bool(e and e.get("status") == "ok" and e.get("version") == version)


def record(journal: Journal, step_id: str, version: str, status: str,
           detail: str, ts: str) -> None:
    journal[step_id] = {"status": status, "version": version, "detail": detail, "ts": ts}


def completed_order(journal: Journal) -> list[str]:
    """Completed (ok) step ids in insertion order."""
    return [sid for sid, e in journal.items() if e.get("status") == "ok"]


def rollback_order(journal: Journal) -> list[str]:
    """Completed steps in reverse order (last completed undone first)."""
    return list(reversed(completed_order(journal)))


def rollback_plan(journal: Journal, step_undo: dict[str, str]) -> list[str]:
    """Return the ordered list of undo operations for completed steps.

    `step_undo` maps step_id -> undo action description. Steps without an undo
    action are skipped (their artifact is left for manual cleanup, never data).
    """
    plan: list[str] = []
    for sid in rollback_order(journal):
        if sid in step_undo:
            plan.append(step_undo[sid])
    return plan


def reset_releases(layout, journal: Journal, step_undo: dict[str, str]) -> list[str]:
    """Undo completed steps in reverse, preserving protected top dirs.

    Returns the list of performed undo actions. Never touches `data/`.
    """
    done: list[str] = []
    for sid in rollback_order(journal):
        action = step_undo.get(sid)
        if not action:
            continue
        # safety: undo only acts inside releases/state, never protected dirs
        if any(seg in PROTECTED_TOP_DIRS for seg in action.split("/")):
            continue
        done.append(action)
        journal.pop(sid, None)
    return done
