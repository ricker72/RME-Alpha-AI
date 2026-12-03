"""OTMM parity — formato minimap de RME (source/iomap_otmm.h). Etapa 1: API honesta.

No implementa el binario aún; documenta el contrato y delega al Core
certificado para lectura real. Evita inventar opcodes.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PARITY_STATUS = "header-etapa-7"
UPSTREAM_SOURCE = "source/iomap_otmm.h"


@dataclass(frozen=True)
class OtmmHeader:
    magic: bytes
    version: int

    def is_supported(self) -> bool:
        return self.magic == b"OTMM" and self.version >= 1


def is_otmm_file(path: str | Path) -> bool:
    return Path(path).suffix.casefold() == ".otmm"


def describe() -> dict[str, str]:
    return {
        "status": PARITY_STATUS,
        "upstream": UPSTREAM_SOURCE,
        "reads_via": "certified Core (adapter CertifiedMapMutationBridge)",
    }
