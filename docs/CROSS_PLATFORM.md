# Cross-Platform — RME Alpha AI

## Matriz soportada

| SO | Estado | Notas |
|----|--------|-------|
| Windows 10/11 64-bit | ✅ Plataforma principal | PySide6 Qt |
| Linux (Ubuntu 22.04+) | ✅ CI | Python 3.11+, PySide6 |
| macOS 12+ | ✅ CI | Python 3.11+, PySide6 |

## Rutas

- No usar rutas absolutas Windows (`C:\...`).
- Usar `pathlib.Path`, `os.path.expanduser`, `platformdirs` para directorios de usuario.
- Separadores de ruta manejados por `pathlib` (no concatenar strings manualmente).

## Shell

- No asumir `cmd`/`powershell`; usar Python puro o detección de shell.
- Scripts de construcción: preferir Python sobre shell.

## Binarios

- No embeber `.exe` en el repositorio.
- Dependencias nativas (Qt, etc.) documentadas por gestor de paquetes:
  - Linux: `apt-get install python3-pyside6`
  - macOS: `brew install pyside6`
  - Windows: `pip install PySide6`

## Empaquetado

- PyInstaller con `--osx-bundle-identifier` para macOS.
- `manylinux` / `AppImage` para Linux.
- Alternativa recomendada: distribución vía `pipx` / `uv` cuando sea viable.

## UI

- Verificar fuentes, DPI scaling, tema oscuro/claro.
- Atajos: `Cmd` en macOS, `Ctrl` en Windows/Linux.

## Tests

- Marcar tests dependientes de SO con `@pytest.mark.skipif(sys.platform==...)`.
- Cobertura en los 3 SO vía CI.
