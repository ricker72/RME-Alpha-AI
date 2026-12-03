# skill.docs_sync

## Descripción

Verifica que la documentación del proyecto esté sincronizada con el estado real del repositorio:

- `README.md` existe y contiene secciones clave (instalación, uso, licencia).
- `CHANGELOG.md` existe y tiene entradas recientes.
- Carpeta `docs/` contiene los documentos esperados (`ARCHITECTURE.md`, `SECURITY.md`, `SKILLS.md`, `CI.md`, `CROSS_PLATFORM.md`).
- Detecta secciones obsoletas o faltantes comparando contra una lista de referencia.

Es de solo lectura: no modifica documentación.

## Formato de salida

- `.ai/reports/<timestamp>/docs_sync.json` — JSON estructurado.
- `.ai/reports/<timestamp>/docs_sync.md` — Markdown legible con tabla de hallazgos.

## Invocación CLI

```bash
python -m tools.skills run skill.docs_sync --root <ruta>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.docs_sync
```

## Precondiciones

Ninguna.

## Postcondiciones

Existen `docs_sync.json` y `docs_sync.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
