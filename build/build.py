#!/usr/bin/env python3
"""Thin wrapper: build the Perpl_onprem distributable ZIP.

Run from the package root:
    python build\build.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from installer.package_build import build_dist  # noqa: E402


def main() -> int:
    result = build_dist(ROOT)
    print(f"ZIP:     {result['zip_path']}")
    print(f"SHA256:  {result['sha256']}")
    print(f"SIZE:    {result['size']}")
    print(f"FILES:   {result['file_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
