# Worktree — RME Alpha AI

## Estructura de ramas

| Rama | Propósito |
|------|-----------|
| `main` | Estable, releases |
| `develop` | Integración de features |
| `release/*` | Preparación de release |
| `hotfix/*` | Correcciones críticas en main |
| `feature/*` | Nuevas funcionalidades |

## Comandos de worktree

```bash
# Crear worktree para main
git worktree add ../rme-main main

# Crear worktree para develop
git worktree add ../rme-develop develop

# Crear worktree para feature
git worktree add ../rme-feature-x feature/x

# Listar worktrees
git worktree list

# Eliminar worktree
git worktree remove ../rme-feature-x
```

## Reglas

- Un worktree por rama activa.
- No editar directamente en `main`; usar `develop` o `feature/*`.
- Merge solo vía PR aprobado.
- Antes de cambiar de rama en un worktree, hacer commit o stash.
