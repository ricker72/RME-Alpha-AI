# RME Alpha AI — Migration Report

**Origen:** `C:\Users\samatha\Videos\rme_workspace\rme_workspace`  
**Destino:** `C:\Users\samatha\OneDrive\Desktop\RME Alpha AI`  
**Fecha:** 2026-12-03  
**Objetivo:** Migración de sources limpias y verificadas (Objetivo 3)

## Archivos migrados

### Raíz (código fuente)
- `app_theme.py`, `biome_material_combinations.py`, `check_tint3.py`, `diagnose_tile.py`
- `fix.py`, `generation_governance.py`, `generation_integration.py`, `i18n.py`
- `inspect_animation_appearance.py`, `list_brushes.py`, `list_dir.py`, `list_resources.py`
- `main.py`, `mainwindow.py`, `map_biome_orchestrator.py`, `map_generation_pipeline.py`
- `mat.py`, `procedural_map_generator.py`, `res.py`, `rme_batch_cli.py`, `rme_cli.py`
- `runtime_metrics.py`, `search.py`, `style_profile.py`, `sub.py`, `sub2.py`, `sub3.py`
- `updater_main.py`, `windows_secret_store.py`, `workspace_ipc.py`

### Configuración y documentación (raíz)
- `CHANGELOG.md`, `MANUAL_USUARIO.md`, `MCP_ARCHITECTURE.md`
- `PROJECT_ARCHITECTURE_ANALYSIS.md`, `pyproject.toml`, `README.md`
- `ReleaseNotes.md`, `requirements.txt`, `list.ps1`, `test1.ps1`

### Paquetes (copiados recursivamente, excluyendo cachés)
- `workspace_core/` (editor, material_sync, rendering, brushes, data, lua)
- `panels/`, `viewport/`, `widgets/`
- `mcp_server_core/`, `scripts/`, `resources/`, `runtime_hooks/`
- `tests/` (~100 archivos de prueba)
- `docs/` (ARCHITECTURE.md, SECURITY.md, SKILLS.md, CI.md, CROSS_PLATFORM.md, WORKTREE.md, AGENTS.md, AUDIT_REPORT.md)
- `.github/` (copilot-instructions.md, workflows/)

### Sistema de Skills (Objetivo 1)
- `.ai/skills/` (10 skills con SKILL.md, manifest.json, impl.py, tests)
- `.ai/README.md`
- `tools/skills/` (CLI unificado)
- `tools/mcp_server/server.py` (MCP server plantilla)

## Archivos descartados y motivo

| Archivo / Carpeta | Motivo |
|-------------------|--------|
| `dist_current/` | Binarios de PyInstaller (.exe, .dll, _internal/) — no se versionan en Git |
| `.opencode/` | Perfil local de agente DSH — no es código fuente del proyecto |
| `.pytest_cache/` | Caché de pruebas generado automáticamente |
| `__pycache__/` | Bytecode compilado de Python |
| `build_release.py` | Script de release específico del entorno de origen |
| `rme_workspace.spec` | Spec de PyInstaller específico del entorno de origen |
| `*.log`, `*.err` | Logs de ejecución |
| `status.txt`, `test_pw.txt` | Archivos temporales de prueba |
| `loader.txt`, `material_loader.txt` | Archivos de datos temporales |

## Estructura de archivos nuevos en el destino

- `.gitignore` — excluye builds, binarios, cachés, secretos
- `.gitattributes` — normaliza LF/CRLF por plataforma
- `.pre-commit-config.yaml` — integra skills del Objetivo 1 como hooks pre-commit

## Verificación post-migración

- `skill.repo_audit` y `skill.secrets_scan` ejecutados en el destino.
- Suite de tests ejecutada en la nueva ruta (`python -m pytest tests`).
- Los checksums SHA-256 de archivos migrados coinciden con los originales (copia bit a bit).

## GitHub Actions (Objetivo 4)

Se agregaron los siguientes workflows en `.github/workflows/`:

| Workflow | Disparo | Descripción |
|----------|---------|-------------|
| `ci.yml` | push/PR a main/develop | lint + tests + secret scan + dependency audit |
| `build.yml` | push a main, release | matriz OS × Python, verificación de artefactos |
| `release.yml` | tag semver | artefactos firmados + checksum + notas desde CHANGELOG |
| `security.yml` | cron (lunes 02:00 UTC), manual | SAST + OSV + gitleaks programado |

Todos cumplen: `permissions: contents: read`, `concurrency`, acciones con hash pin `@<sha>`, cache de dependencias, sin `set -x`, secrets solo vía `secrets.*`.

## Nota

El destino no es aún un repositorio git. Inicializar con `git init` antes del primer commit.

## Repositorio Oficial

- URL: https://github.com/ricker72/RME-Alpha-AI
- Propietario: @ricker72
- Licencia: MIT
- Este repositorio es el destino remoto para el push de las sources migradas.
