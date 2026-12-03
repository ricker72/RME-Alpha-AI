# skill.otbm_validate

## Descripción

Validador semántico de mapas OTBM (OpenTibia Map Binary). Verifica:

- Estructura básica del archivo OTBM (magic bytes, versión).
- Presencia de items válidos y atributos esperados.
- Referencias cruzadas entre tiles y elementos del mapa.
- Coherencia de dimensiones y límites del mapa.

Es de solo lectura: no modifica el archivo OTBM.

Nota: el parser completo de OTBM depende de la especificación del cliente Tibia. Este skill realiza validación de estructura básica y reporta hallazgos; si se necesita validación profunda, integrar contra el Core certificado de RME Alpha AI.

## Formato de salida

- `.ai/reports/<timestamp>/otbm_validate.json` — JSON estructurado.
- `.ai/reports/<timestamp>/otbm_validate.md` — Markdown legible con tabla de errores.

## Invocación CLI

```bash
python -m tools.skills run skill.otbm_validate --otbm <ruta_al_archivo_otbm>
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.otbm_validate --otbm maps/ejemplo.otbm
```

## Precondiciones

El archivo .otbm debe existir en la ruta indicada.

## Postcondiciones

Existen `otbm_validate.json` y `otbm_validate.md` bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
