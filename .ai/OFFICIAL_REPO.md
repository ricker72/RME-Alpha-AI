# Repositorio Oficial — RME Alpha AI

**URL:** https://github.com/ricker72/RME-Alpha-AI  
**Propietario:** @ricker72  
**Licencia:** MIT  

Este archivo registra el repositorio remoto oficial para referencia del sistema de skills y cualquier agente que trabaje sobre este proyecto.

## Comandos para subir las sources migradas

```bash
cd "C:\Users\samatha\OneDrive\Desktop\RME Alpha AI"
git init
git add .
git commit -m "feat(migration): sources limpias migradas con sistema de skills, auditoría y CI/CD"
git remote add origin https://github.com/ricker72/RME-Alpha-AI.git
git branch -M main
git push -u origin main
```

## Notas

- El destino local aún no es un repositorio git; inicializar con `git init` antes del primer commit.
- No incluir binarios (`dist_current/`, `.exe`, `.dll`, `_internal/`) ni cachés (`.gitignore` ya los excluye).
- Las 10 skills del Objetivo 1 están operativas para auditar antes de cualquier push (`skill.edit_guard`).
