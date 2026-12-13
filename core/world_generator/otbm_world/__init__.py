"""WGL-08 OTBM world serialization layer.

The eager ``from .compiler import ...`` re-export created an import cycle:
``core.editor.__init__`` -> ``core.otbm`` -> ``lossless_document`` -> this
package -> ``compiler`` -> back into the still-initializing
``core.editor.otbm_roundtrip_validator``. The re-exports are now lazy
(PEP 562) so importing the package no longer pulls ``compiler`` at init time.
"""

from typing import Any

__all__ = ["OtbmWorldCompiler", "compile_otbm_world"]


def __getattr__(name: str) -> Any:
    if name in __all__:
        from . import compiler as _compiler

        return getattr(_compiler, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
