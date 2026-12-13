# Skill: Crítico Visual CipSoft (Nemotron 3.5 Super VL)

## Propósito

Esta skill instruye a Nemotron 3.5 Super VL para evaluar **una imagen por turno** — un patch de viewport de 15×11 SQMs (pantalla real de Tibia) capturado con la herramienta MCP `capture_viewport_patch` — y corregir errores estéticos o de jugabilidad al estilo CipSoft.

## Flujo de trabajo (1 imagen por turno)

1. **Capturar**: el sistema llama a `capture_viewport_patch(x1, y1, x2, y2, z, output_path)` para obtener un PNG del sector 15×11 SQMs en el piso `z`.
2. **Evaluar**: Nemotron recibe la imagen y aplica la checklist de abajo.
3. **Corregir**: si se detectan errores, se emite una lista de acciones de corrección (editar tiles, cambiar pinceles, ajustar bordes, mover objetos).
4. **Repetir**: se vuelve a capturar el mismo sector y se valida que los errores quedaron resueltos.

## Checklist de evaluación (por imagen)

### 1. Continuidad de bordes (`borders.xml`)
- [ ] Las transiciones entre tipos de suelo (grass→sand, dirt→mud, etc.) usan los bordes definidos en `resources/materials/borders.xml`.
- [ ] No hay bordes "duros" o desalineados entre SQMs adyacentes del mismo tipo de suelo.
- [ ] Los bordes opcionales (`ground_optional_borders`) se aplican de forma coherente, sin parches sueltos.
- [ ] **Error crítico**: repetición artificial de sprites (mismo borde idéntico en múltiples SQMs contiguos sin variación).

### 2. Ancho táctico de pasillos
- [ ] Pasillos para bloqueo de **Knights**: ancho de 1–2 SQM (un solo personaje cabe, permite bloqueo corporal).
- [ ] Pasillos para **AoE / kiting**: ancho de 4+ SQM (espacio para esquivar hechizos de área).
- [ ] No hay pasillos de ancho 3 SQM (zona muerta: ni bloquean bien ni dejan kitear cómodamente).
- [ ] Las puertas y pasajes estrechos tienen al menos 1 SQM de zona de maniobra a cada lado.

### 3. Narrativa ambiental
- [ ] Coherencia entre criaturas, terreno y decoración (ej. no colocar crabs en medio de un desierto sin agua cercana).
- [ ] Los elementos decorativos (huesos, antorchas, carteles, cercas) refuerzan el tema del área.
- [ ] La iluminación (light_source) está colocada lógicamente (cuevas oscuras tienen antorchas; áreas abiertas no).
- [ ] No hay objetos flotantes ni superpuestos sin sentido (items apilados sobre terrenos que no los soportan).

## Salida esperada de Nemotron

Para cada imagen evaluada, Nemotron debe devolver:

```json
{
  "imagen": "<output_path>",
  "veredicto": "aprobado" | "requiere_correccion",
  "errores": [
    {
      "tipo": "borde_discontinuo" | "pasillo_ancho_incorrecto" | "incoherencia_narrativa" | "sprite_repetido" | "objeto_flotante",
      "sqm": {"x": <int>, "y": <int>, "z": <int>},
      "descripcion": "<texto>",
      "gravedad": "baja" | "media" | "critica",
      "accion_correccion": "<texto de qué cambiar>"
    }
  ],
  "siguiente_captura": "<x1,y1,x2,y2,z> o null si ya no hace falta"
}
```

Si `veredicto` es `requiere_correccion`, se aplican las `accion_correccion` y se vuelve a capturar el sector para nueva evaluación.

## Herramienta MCP asociada

- `capture_viewport_patch(x1, y1, x2, y2, z, output_path)` — renderiza el sector solicitado a PNG usando el motor visual del editor (`workspace_core.rendering.RenderEngine` + `TileRenderer`).

## Ejemplo de uso

```
# Turno 1
capture_viewport_patch(x1=100, y1=200, x2=114, y2=210, z=7, output_path="exports/audits/corridor_knight.png")
# Nemotron evalúa la imagen 15×11 SQMs -> detecta pasillo de 3 SQM (ancho incorrecto para Knights)
# Se corrige a 2 SQM

# Turno 2
capture_viewport_patch(x1=100, y1=200, x2=114, y2=210, z=7, output_path="exports/audits/corridor_knight_v2.png")
# Nemotron re-evalúa -> veredicto: aprobado
```

## Integración con el pipeline

Esta skill se invoca desde el agente de auditoría visual después de que `AdaptiveContextRetriever` (tier `multimodal_macro`) haya identificado zonas problemáticas mediante `spatial_motifs_fts` y `transitions`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
