# CI — RME Alpha AI

## Estructura de ramas y worktrees

- `main` — estable.
- `develop` — integración.
- `release/*`, `hotfix/*`, `feature/*` — ramas de ciclo de vida.

Worktrees locales (documentar en `docs/WORKTREE.md`):

```bash
git worktree add ../rme-main main
git worktree add ../rme-develop develop
git worktree add ../rme-feature-x feature/x
```

## GitHub Actions (`.github/workflows/`)

| Workflow | Disparo | Descripción |
|----------|---------|-------------|
| `ci.yml` | PR / push | lint + tests + secret scan + dependency audit |
| `build.yml` | push, release | matriz OS × Python, verificación de artefactos |
| `release.yml` | tag semver | artefactos firmados + checksum + notas desde CHANGELOG |
| `security.yml` | cron + manual | SAST + OSV + gitleaks programado |

## Reglas de seguridad en CI

- Ningún workflow ejecuta código de PRs fork sin aprobación explícita.
- Secrets solo vía `secrets.*`, nunca en logs; `set -x` prohibido en pasos con secretos.
- Builds reproducibles: pin de versiones, lockfiles, hash pinning de actions (`@<sha>`).
- `permissions: contents: read` por defecto; `concurrency` para cancelar runs obsoletos.
- Cache de dependencias habilitado.

## Umbrales

- Cobertura mínima: 80% (`skill.test_runner --threshold 80`)
- Skills de seguridad deben pasar antes de cualquier merge (`skill.edit_guard`)
