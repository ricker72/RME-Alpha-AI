# skill.secrets_scan

## Descripción

Escaneo de secretos y credenciales expuestas en el árbol del proyecto. Detecta:

- Claves API, tokens, secrets (`API_KEY`, `SECRET`, `password=`, `passwd=`, `token=`, `apikey`)
- IPs, hosts, endpoints, URLs, DSNs (cadenas de conexión a bases de datos)
- Certificados y claves privadas (`*.pem`, `*.pfx`, `*.key`, `*.crt`, `*.p12`)
- Archivos de entorno (`.env`, `.env.*`, `config*.json` con claves)
- Credenciales hardcoded en código fuente

Es de solo lectura: no modifica ningún archivo. Si `gitleaks`, `trufflehog` o `detect-secrets` están disponibles se usan; de lo contrario, se aplica una implementación propia basada en expresiones regulares.

## Formato de salida

- `.ai/reports/<timestamp>/secrets_scan.json` — JSON estructurado con hallazgos.
- `.ai/reports/<timestamp>/secrets_scan.md` — Markdown legible con tabla de hallazgos.

## Invocación CLI

```bash
python -m tools.skills run skill.secrets_scan --root <ruta>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.secrets_scan
```

## Precondiciones

Ninguna.

## Postcondiciones

Existen `secrets_scan.json` y `secrets_scan.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
