# skill.build_matrix

## Descripción

Verificación de compilación multiplataforma local. Detecta las herramientas de build disponibles en el sistema actual y verifica que los artefactos del proyecto (Python, PyInstaller spec) sean consistentes.

No compila para todos los sistemas en una sola máquina (imposible), pero documenta:
- Qué compiladores/entornos están disponibles (Python, PyInstaller, cargo, gcc, etc.)
- Si `pyproject.toml` y `requirements.txt` son consistentes
- Si el archivo spec de PyInstaller existe y es válido
- Qué plataformas se podrían objetivar desde el SO actual

Es de solo lectura: no compila ni genera artefactos.

## Formato de salida

- `.ai/reports/<timestamp>/build_matrix.json` — JSON estructurado.
- `.ai/reports/<timestamp>/build_matrix.md` — Markdown legible con matriz de plataformas.

## Invocación CLI

```bash
python -m tools.skills run skill.build_matrix --root <ruta>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.build_matrix
```

## Precondiciones

Ninguna.

## Postcondiciones

Existen `build_matrix.json` y `build_matrix.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
