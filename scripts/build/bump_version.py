"""Single-step version bump for RME Alpha AI (no double work).

Usage:
    python scripts/bump_version.py v1.0.1-alpha --rev 10 --summary "hybrid planner, hybrid decoder"

Does, in order:
  1. Validates the new tag against scripts/release_version.py VERSION_RE.
  2. Syncs workspace_core/updater.py CURRENT_RELEASE to the new tag, so the
     compiled RMEUpdater flow compares against the shipped version.
  3. Stamps ReleaseNotes.md header (**Version:** / **Date:**); the rev-N
     section body with the fixes stays manual (write it before building).
  4. Prints the next recommended tag for the following update.

The user build itself is compiled + deployed by build_release.py
(RME_DEPLOY_USER=1), which reads the bumped CURRENT_RELEASE.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.build.release_version import VERSION_RE, recommend_next  # noqa: E402

UPDATER = ROOT / "workspace_core" / "updater.py"
NOTES = ROOT / "ReleaseNotes.md"


def sync_updater(version: str) -> None:
    text = UPDATER.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'^CURRENT_RELEASE = ".*"$',
        f'CURRENT_RELEASE = "{version}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1 or f'CURRENT_RELEASE = "{version}"' not in updated:
        raise SystemExit("updater.py CURRENT_RELEASE line not found; aborting")
    UPDATER.write_text(updated, encoding="utf-8")


def stamp_notes(version: str, rev: str | None, summary: str | None) -> None:
    text = NOTES.read_text(encoding="utf-8")
    pretty = version.lstrip("v").replace("-alpha", " Alpha").replace("-beta", " Beta")
    today = datetime.date.today().isoformat()
    if rev and summary:
        header_version = (
            f"**Version:** {pretty} (`{version}`)\n"
            f"**Date:** {today} (rev. {rev} — {summary})"
        )
    else:
        header_version = f"**Version:** {pretty} (`{version}`)\n**Date:** {today}"
    updated, count = re.subn(
        r"^\*\*Version:\*\* .*$",
        header_version.splitlines()[0],
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise SystemExit("ReleaseNotes.md **Version:** line not found; aborting")
    if rev and summary:
        updated, count = re.subn(
            r"^\*\*Date:\*\* .*$",
            header_version.splitlines()[1],
            updated,
            count=1,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise SystemExit("ReleaseNotes.md **Date:** line not found; aborting")
    NOTES.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bump RME Alpha AI version everywhere.")
    parser.add_argument("version", help="New tag, e.g. v1.0.1-alpha")
    parser.add_argument("--rev", default=None, help="ReleaseNotes rev number, e.g. 10")
    parser.add_argument("--summary", default=None, help="ReleaseNotes rev summary line")
    args = parser.parse_args()
    version = str(args.version).strip()
    if VERSION_RE.fullmatch(version) is None:
        raise SystemExit(f"Invalid release version {version!r}")
    if (args.rev is None) != (args.summary is None):
        raise SystemExit("--rev and --summary must be given together")
    sync_updater(version)
    stamp_notes(version, args.rev, args.summary)
    print(f"Bumped to {version} (updater synced, ReleaseNotes stamped)")
    print(f"Next after this one: {recommend_next(version)}")
    print("Now write the rev section body, then: set RME_DEPLOY_USER=1 and run build_release.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
