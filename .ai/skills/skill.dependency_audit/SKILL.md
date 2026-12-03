# skill.dependency_audit

## Descripción

Auditoría de dependencias del proyecto. Detecta qué gestores de paquetes están presentes (pip/requirements.txt, npm/package.json, cargo/Cargo.toml) y ejecuta los escáneres disponibles:

- `pip-audit` (Python)
- `npm audit` (Node.js)
- `cargo audit` (Rust)
- `osv-scanner` (multilenguaje, si está instalado)

Genera un SBOM ligero (CycloneDX JSON) con las dependencias detectadas cuando sea posible.

Es de solo lectura: no instala, no modifica y no elimina dependencias.

## Formato de salida

- `.ai/reports/<timestamp>/dependency_audit.json` — JSON estructurado.
- `.ai/reports/<timestamp>/dependency_audit.md` — Markdown legible con tabla de avisos.

## Invocación CLI

```bash
python -m tools.skills run skill.dependency_audit --root <ruta>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.dependency_audit
```

El proyecto usa `requirements.txt` y `pyproject.toml` (Python), por lo que se ejecuta `pip-audit` si está disponible; de lo contrario, se registra la herramienta como ausente sin fallar silenciosamente.

## Precondiciones

Ninguna.

## Postcondiciones

Existen `dependency_audit.json` y `dependency_audit.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
