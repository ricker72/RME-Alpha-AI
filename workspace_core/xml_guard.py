"""Guarded XML parsing for user-influenced files (shared maps, server packs).

Threat: ``xml.etree`` never resolves *external* entities, but it does expand
*internal* entities, so a ``<!DOCTYPE``/``<!ENTITY`` payload smuggled into a
shared file (spawn sidecar, creature catalog, zones export, mock map) can
trigger exponential entity expansion ("billion laughs") and exhaust memory
long before any semantic validation runs.

This helper enforces, before ``ET.fromstring`` ever sees the bytes:

- the path is a regular file (never a directory/FIFO/device);
- the size stays under a per-caller cap (stat first, read once);
- the content carries no ``<!DOCTYPE`` or ``<!ENTITY`` declarations
  (case-insensitive scan — local contract; DTDs are never legitimate in
  these formats, so rejection is fail-closed, not lossy).

Shipped, versioned trees (``resources/materials``, ``data-<tag>/``) keep
their existing parsers: they are not user input.
"""
from __future__ import annotations

from pathlib import Path
import re
import xml.etree.ElementTree as ET


class XmlGuardError(ET.ParseError):
    """A shared XML file was refused before parsing.

    Subclasses ``ET.ParseError`` on purpose: every existing caller already
    handles ``(OSError, ET.ParseError)`` fail-closed, so guarded parsers stay
    drop-in and no refusal can ever propagate as an unexpected exception.
    """


_DOCTYPE_RE = re.compile(rb"<!\s*DOCTYPE", re.IGNORECASE)
_ENTITY_RE = re.compile(rb"<!\s*ENTITY", re.IGNORECASE)


def read_xml_guarded(
    path: str | Path, *, max_bytes: int, what: str = "XML file"
) -> ET.Element:
    """Read and parse ``path`` under size/DTD guards. Raises XmlGuardError."""
    try:
        candidate = Path(path).expanduser()
    except (TypeError, ValueError) as exc:
        raise XmlGuardError(f"{what}: invalid path ({exc})") from exc
    if not candidate.is_file():
        raise XmlGuardError(f"{what}: not a regular file")
    try:
        size = candidate.stat().st_size
    except OSError as exc:
        raise XmlGuardError(f"{what}: unreadable ({exc})") from exc
    if size > max_bytes:
        raise XmlGuardError(
            f"{what}: {size} bytes exceeds the {max_bytes}-byte cap"
        )
    try:
        data = candidate.read_bytes()
    except OSError as exc:
        raise XmlGuardError(f"{what}: unreadable ({exc})") from exc
    if _DOCTYPE_RE.search(data) or _ENTITY_RE.search(data):
        raise XmlGuardError(
            f"{what}: DTD/entity declarations are not allowed"
        )
    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        raise XmlGuardError(f"{what}: malformed XML ({exc})") from exc
