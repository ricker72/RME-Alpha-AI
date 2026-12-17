# skill.static_analysis

## Descripción

Análisis estático de código fuente. Detecta el lenguaje predominante y ejecuta los linters/analizadores disponibles:

- Python: `ruff`, `mypy`, `bandit`, `semgrep`
- C/C++: `clang-tidy`, `cppcheck`
- Otros lenguajes: se registran como no soportados si no hay herramienta

Es de solo lectura: no modifica ningún archivo.

## Formato de salida

- `.ai/reports/<timestamp>/static_analysis.json` — JSON estructurado.
- `.ai/reports/<timestamp>/static_analysis.md` — Markdown legible con tabla de hallazgos.

## Invocación CLI

```bash
python -m tools.skills run skill.static_analysis --root <ruta>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.static_analysis
```

El proyecto es principalmente Python (`main.py`, `mcp_server.py`, `tests/`, `workspace_core/`). Se ejecutan `ruff`, `mypy` y `bandit` si están instalados; de lo contrario, se registran como ausentes sin fallar silenciosamente.

## Precondiciones

Ninguna.

## Postcondiciones

Existen `static_analysis.json` y `static_analysis.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
