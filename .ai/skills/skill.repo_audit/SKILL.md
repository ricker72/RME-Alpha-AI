# skill.repo_audit

## Descripción

Inventario del árbol del proyecto: lista archivos y directorios, detecta binarios, comprueba existencia de `.gitignore`, calcula tamaños totales, detecta archivos de licencia y reporta posibles archivos huérfanos (referenciados en código pero no presentes en disco, cuando sea detectable estáticamente).

Es de solo lectura: no modifica ningún archivo del repositorio.

## Formato de salida

- `.ai/reports/<timestamp>/repo_audit.json` — JSON estructurado.
- `.ai/reports/<timestamp>/repo_audit.md` — Markdown legible.

## Invocación CLI

```bash
python -m tools.skills run skill.repo_audit --root <ruta>
```

Si se omite `--root`, se usa la raíz del workspace actual.

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.repo_audit
```

Produce un reporte que puede alimentar a `skill.edit_guard` antes de cualquier escritura.

## Precondiciones

Ninguna.

## Postcondiciones

Existen `repo_audit.json` y `repo_audit.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
