"""Portable layout: separate releases / config / state / user data.

Four separated trees so that re-install, rollback and secret handling never
touch user data:
  releases/  immutable install artifacts (node, python, opencode, node_modules,
             prefect venv, mcp-proxy)
  config/    applied settings (opencode.jsonc, ngrok policy, installer config)
  state/     installer state (journal, versions, lock, DPAPI secret blobs)
  data/      user data (project dir, agent catalog, Prefect home)

`data/` is treated as protected: no operation in this installer deletes it.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROTECTED_TOP_DIRS = ("data",)


@dataclass(frozen=True)
class Layout:
    root: Path

    @property
    def releases(self) -> Path:
        return self.root / "releases"

    @property
    def config(self) -> Path:
        return self.root / "config"

    @property
    def state(self) -> Path:
        return self.root / "state"

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def journal_path(self) -> Path:
        return self.state / "journal.json"

    @property
    def lock_path(self) -> Path:
        return self.state / "install.lock"

    @property
    def versions_path(self) -> Path:
        return self.state / "versions.json"

    @property
    def secrets_dir(self) -> Path:
        return self.state / "secrets"

    def ensure_dirs(self) -> None:
        for d in (self.releases, self.config, self.state, self.data, self.secrets_dir):
            d.mkdir(parents=True, exist_ok=True)

    def is_clean(self) -> bool:
        """Nothing applied yet (no journal)."""
        return not self.journal_path.exists()

    def top_dirs(self) -> dict[str, Path]:
        return {
            "releases": self.releases,
            "config": self.config,
            "state": self.state,
            "data": self.data,
        }
