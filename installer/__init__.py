"""Perpl_onprem portable installer (preparation package for laptop_2).

Self-contained Python (stdlib only in the core); no Prefect, no H2 paths.
Single local run: diagnose (read-only, default) -> explicit confirm -> verify
authenticity/versions -> apply -> report. Stops on unverified dependencies.
"""
from __future__ import annotations

__version__ = "0.2.0"
PACKAGE_NAME = "Perpl_onprem"
