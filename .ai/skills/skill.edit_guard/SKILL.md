# skill.edit_guard

## Descripción

Pre-commit hook lógico que se invoca **ANTES de cualquier escritura** en el repositorio. Ejecuta los skills de seguridad requeridos y, si alguno detecta hallazgos críticos o altos sin remediación, devuelve código de salida ≠ 0 para bloquear la edición.

Skills de seguridad verificados por defecto:
- `skill.repo_audit` — inventario, binarios, .gitignore
- `skill.secrets_scan` — secretos, claves, credenciales
- `skill.dependency_audit` — dependencias con CVEs
- `skill.static_analysis` — análisis estático de código

## Formato de salida

- `.ai/reports/<timestamp>/edit_guard.json` — JSON estructurado.
- `.ai/reports/<timestamp>/edit_guard.md` — Markdown legible con veredicto.

## Invocación CLI

```bash
python -m tools.skills run skill.edit_guard --root <ruta>
```

## Reglas de invocación obligatoria

- NINGUNA IA ni agente puede editar archivos sin antes ejecutar (o simular y registrar) `skill.edit_guard`.
- `skill.edit_guard` debe devolver código de salida ≠ 0 si algún skill de seguridad falla.
- Todo resultado se persiste en `.ai/reports/<timestamp>/`.

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.edit_guard
```

## Precondiciones

Los skills de seguridad deben existir en `.ai/skills/`.

## Postcondiciones

Existen `edit_guard.json` y `edit_guard.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
