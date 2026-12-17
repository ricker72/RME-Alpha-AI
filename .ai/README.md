# RME Alpha AI — Sistema de Skills

Este directorio contiene el sistema de **Skills** reutilizables por cualquier IA/modelo/agente (Claude, GPT, Llama, local, etc.). Cada skill vive en `.ai/skills/<nombre_skill>/` y es invocable por CLI mediante `python -m tools.skills`.

## Estructura

```
.ai/
├── README.md              # este archivo
├── skills/
│   ├── skill.repo_audit/           # 1. Inventario del árbol, binarios, .gitignore
│   ├── skill.secrets_scan/         # 2. Escaneo de secretos y credenciales
│   ├── skill.dependency_audit/     # 3. Auditoría de dependencias (pip/npm/cargo, SBOM)
│   ├── skill.static_analysis/      # 4. Análisis estático (ruff, mypy, bandit, semgrep...)
│   ├── skill.test_runner/          # 5. Ejecución de suite de pruebas + cobertura
│   ├── skill.build_matrix/         # 6. Verificación de compilación multiplataforma
│   ├── skill.edit_guard/           # 7. Pre-commit lógico (bloquea writes si seguridad falla)
│   ├── skill.docs_sync/            # 8. Verificación de documentación sincronizada
│   ├── skill.otbm_validate/        # 9. Validador semántico de mapas OTBM
│   └── skill.mcp_server/           # 10. Plantilla de MCP server (stdio/HTTP)
├── reports/                      # reportes generados por cada ejecución
└── ...
```

Cada skill contiene:
- `manifest.json` — metadatos (name, version, description, triggers, inputs, outputs, preconditions, postconditions, safety_level).
- `SKILL.md` — documentación legible por humanos e IA.
- `impl.py` — implementación CLI invocada por el CLI unificado.
- `test_*.py` — tests unitarios.

## CLI unificado

Desde la raíz del workspace:

```bash
# Listar skills disponibles
python -m tools.skills list

# Ejecutar un skill
python -m tools.skills run skill.repo_audit
python -m tools.skills run skill.secrets_scan --root <ruta>
python -m tools.skills run skill.test_runner --threshold 80
python -m tools.skills run skill.mcp_server --transport stdio --port 8765

# Ver un reporte por timestamp
python -m tools.skills report 20261203T030249Z
```

## Persistencia de reportes

Cada ejecución genera un reporte en `.ai/reports/<timestamp>/` con:
- `<skill>.json` — JSON estructurado.
- `<skill>.md` — Markdown legible.

## Reglas de invocación obligatoria

1. **NINGUNA IA ni agente puede editar archivos sin antes ejecutar (o simular y registrar) `skill.edit_guard`.**
2. `skill.edit_guard` debe devolver código de salida ≠ 0 si algún skill de seguridad falla.
3. Todo resultado se persiste en `.ai/reports/<timestamp>/` en JSON + Markdown.

## Cómo consumir los skills desde cualquier modelo

1. **Leer el manifest**: `.ai/skills/<skill>/manifest.json` para conocer inputs, outputs, preconditions y safety_level.
2. **Leer la documentación**: `.ai/skills/<skill>/SKILL.md` para ejemplos de uso.
3. **Ejecutar por CLI**: `python -m tools.skills run <skill> --args...`.
4. **Leer el reporte**: `.ai/reports/<timestamp>/<skill>.json` y `.md`.
5. **Antes de escribir**: ejecutar `skill.edit_guard` y verificar que `guard_passed` sea `true`.

## Ejemplo de flujo completo

```bash
# 1. Auditar antes de editar
python -m tools.skills run skill.edit_guard

# 2. Si pasó, ejecutar skill de negocio
python -m tools.skills run skill.repo_audit

# 3. Leer el reporte generado en .ai/reports/<timestamp>/
```

## MCP server

El skill `skill.mcp_server` genera `tools/mcp_server/server.py`, un servidor MCP que expone `repo_audit`, `secrets_scan` y `static_analysis` por stdio o HTTP:

```bash
python tools/mcp_server/server.py --transport stdio
python tools/mcp_server/server.py --transport http --port 8765
```

## Tests

Cada skill tiene sus propios tests unitarios. Ejecutar todos:

```bash
python -m pytest .ai/skills/ -v
```

## Licencia

MIT — parte del proyecto RME Alpha AI (@ricker72).
