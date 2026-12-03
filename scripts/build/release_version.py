"""Release version policy for user-facing RME Alpha AI builds.

Catalog scheme (from v1.0.1-alpha on): bare ``-alpha`` tags increment the
patch (v1.0.1-alpha -> v1.0.2-alpha -> ...). Legacy dotted builds
(v1.0.0-alpha.1) keep incrementing their build number, with one defined
migration: v1.0.0-alpha.2 -> v1.0.1-alpha.
"""

from __future__ import annotations

import re


VERSION_RE = re.compile(r"^v?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?:-(?P<channel>alpha|beta)(?:\.(?P<build>\d+))?)?$")


def recommend_next(current: str) -> str:
    """Return the only valid next publication version for the release policy."""
    value = str(current or "").strip()
    match = VERSION_RE.fullmatch(value)
    if match is None:
        raise ValueError(
            f"Invalid release version {current!r}; expected v1.0.1-alpha, "
            "v1.0.2-alpha, v1.0.0-alpha.1, v1.0.0-beta.1, v1.0.0 or v1.0.1"
        )
    major = int(match.group("major"))
    minor = int(match.group("minor"))
    patch = int(match.group("patch"))
    channel = match.group("channel")
    build = match.group("build")
    if channel:
        if build is not None:
            if (major, minor, patch, channel, int(build)) == (1, 0, 0, "alpha", 2):
                return "v1.0.1-alpha"
            if channel == "alpha":
                return f"v{major}.{minor}.{patch}-alpha.{int(build) + 1}"
            return f"v{major}.{minor}.{patch}-beta.{int(build) + 1}"
        return f"v{major}.{minor}.{patch + 1}-{channel}"
    return f"v{major}.{minor}.{patch + 1}"


def recommendation_text(current: str) -> str:
    next_version = recommend_next(current)
    return (
        "RME Alpha AI release version recommendation\n"
        f"Current/base version: {current}\n"
        f"Recommended next publication: {next_version}\n\n"
        "Valid sequence: v1.0.0-alpha.1 -> v1.0.0-alpha.2 -> "
        "v1.0.1-alpha -> v1.0.2-alpha -> ...\n"
        "Publish the recommended version as the GitHub Release tag."
    )


__all__ = ["recommend_next", "recommendation_text", "VERSION_RE"]
