"""App info — constantes verbatim de source/definitions.h. No inventar versiones."""
from __future__ import annotations

UPSTREAM = "source/definitions.h"

APPLICATION_NAME = "Canary's Map Editor"
RME_VERSION_MAJOR = 4
RME_VERSION_MINOR = 0
RME_SUBVERSION = 0
LIVE_NET_VERSION = 5
CLIENT_VERSION = 1100


def version_string() -> str:
    return f"{RME_VERSION_MAJOR}.{RME_VERSION_MINOR}.{RME_SUBVERSION}"


def version_id(major: int = RME_VERSION_MAJOR, minor: int = RME_VERSION_MINOR,
               sub: int = RME_SUBVERSION) -> int:
    return major * 10000000 + minor * 100000 + sub * 1000
