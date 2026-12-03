# Skills — RME Alpha AI

## Sistema de Skills

Todos los skills viven en `.ai/skills/` y se invocan mediante el CLI unificado:

```bash
python -m tools.skills list
python -m tools.skills run <skill> --args...
python -m tools.skills report <timestamp>
```

## Skills disponibles

| Skill | Propósito | Nivel de seguridad |
|-------|-----------|-------------------|
| `skill.repo_audit` | Inventario del árbol, binarios, .gitignore, tamaños, licencias, huérfanos | read_only |
| `skill.secrets_scan` | Escaneo de claves, tokens, IPs, endpoints, DSNs, certificados | read_only |
| `skill.dependency_audit` | pip-audit, npm audit, cargo audit, osv-scanner, SBOM CycloneDX | read_only |
| `skill.static_analysis` | ruff, mypy, bandit, semgrep, clang-tidy, cppcheck según lenguaje | read_only |
| `skill.test_runner` | Suite de pruebas, cobertura, umbral configurable | read_only |
| `skill.build_matrix` | Verificación de compilación multiplataforma local | read_only |
| `skill.edit_guard` | Pre-commit lógico: bloquea writes si skills de seguridad fallan | read_only |
| `skill.docs_sync` | Verifica README, CHANGELOG, docs/ sincronizados | read_only |
| `skill.otbm_validate` | Validador semántico de mapas OTBM | read_only |
| `skill.mcp_server` | Plantilla y bootstrap de MCP server (stdio/HTTP) | read_only |

## Reglas de invocación obligatoria

1. **NINGUNA IA ni agente puede editar archivos sin antes ejecutar (o simular y registrar) `skill.edit_guard`.**
2. `skill.edit_guard` devuelve código de salida ≠ 0 si algún skill de seguridad falla.
3. Todo resultado se persiste en `.ai/reports/<timestamp>/` en JSON + Markdown.

## Flujo antes de editar

```bash
python -m tools.skills run skill.edit_guard
# Si guard_passed = true, se puede proceder con la edición
```

## MCP server

El skill `skill.mcp_server` genera `tools/mcp_server/server.py`, que expone `repo_audit`, `secrets_scan` y `static_analysis` por stdio o HTTP:

```bash
python tools/mcp_server/server.py --transport stdio
python tools/mcp_server/server.py --transport http --port 8765