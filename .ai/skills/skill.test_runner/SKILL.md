# skill.test_runner

## Descripción

Ejecuta la suite de pruebas del proyecto y reporta resultados con cobertura. Umbral configurable: si la cobertura es menor al umbral, el skill devuelve código de salida ≠ 0.

- Detecta `pytest` (Python) y ejecuta `python -m pytest` sobre `tests/`.
- Genera reporte de cobertura con `pytest-cov` si está disponible.
- Umbral por defecto: 80% (configurable con `--threshold`).

Es de solo lectura: no modifica código fuente.

## Formato de salida

- `.ai/reports/<timestamp>/test_runner.json` — JSON estructurado.
- `.ai/reports/<timestamp>/test_runner.md` — Markdown legible con resumen.

## Invocación CLI

```bash
python -m tools.skills run skill.test_runner --root <ruta> --threshold <numero>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.test_runner --threshold 80
```

## Precondiciones

Ninguna.

## Postcondiciones

Existen `test_runner.json` y `test_runner.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
