#!/usr/bin/env python3
"""Idempotently insert the dashboard location block into the HTTPS server."""

from __future__ import annotations

import os
import sys
from pathlib import Path


BEGIN_MARKER = "    # BEGIN FRIDGE DASHBOARD"
INSERTION_MARKER = "    # Other Redirects (Existing)"


def patch_site(site: Path, fragment: Path) -> bool:
    content = site.read_text(encoding="utf-8")
    if BEGIN_MARKER in content:
        return False
    if content.count(INSERTION_MARKER) != 1:
        raise RuntimeError("Could not find the unique nginx insertion marker; no change made")

    block = fragment.read_text(encoding="utf-8").rstrip() + "\n\n"
    updated = content.replace(INSERTION_MARKER, block + INSERTION_MARKER, 1)
    temporary = site.with_name(site.name + ".fridge-dashboard.tmp")
    temporary.write_text(updated, encoding="utf-8")
    source_stat = site.stat()
    os.chmod(temporary, source_stat.st_mode)
    os.chown(temporary, source_stat.st_uid, source_stat.st_gid)
    os.replace(temporary, site)
    return True


def main() -> int:
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} NGINX_SITE NGINX_FRAGMENT", file=sys.stderr)
        return 2
    try:
        changed = patch_site(Path(sys.argv[1]), Path(sys.argv[2]))
    except (OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("nginx site updated" if changed else "nginx site already configured")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
