# 🗺️ RME Alpha AI — v1.0.9 Alpha

![Release](https://img.shields.io/badge/RELEASE-v1.0.9--alpha-7c3aed?style=for-the-badge&logo=github)
![Windows](https://img.shields.io/badge/WINDOWS-x64-0078D4?style=for-the-badge&logo=windows11)
![Shared knowledge](https://img.shields.io/badge/SHARED_KNOWLEDGE-NEON-00e599?style=for-the-badge&logo=postgresql)

**Rev. 18 · 14 de diciembre de 2026**

> [!IMPORTANT]
> RME aprende de los mapas que abres y guardas. Comparte con Neon resúmenes estadísticos; los mapas, coordenadas y stacks permanecen locales.

![Flujo animado de observación, Neon y Planner](https://raw.githubusercontent.com/ricker72/RME-Alpha-AI/main/docs/assets/v1.0.9-neon-knowledge-flow.gif)

## ✨ Novedades de esta versión

### 🔎 Observación de mapas y aprendizaje compartido
- Analiza cada OTBM al abrirlo en segundo plano y conserva conocimiento local.
- Actualiza el análisis al guardar cambios, sin bloquear la edición.
- El visor **Map Observation Inspector** muestra cobertura y minimapa por piso.
- Distingue tiles observados, vacíos confirmados y áreas todavía desconocidas.
- Conserva colores oficiales del minimapa, orden de objetos y atributos de stacks.
- Registra towns, casas, spawns, NPC y tiendas cuando la fuente los incluye.
- Reprocesa fuentes JSONL capturadas con el analizador actualizado.

### 🌐 Neon Data API y contexto del Planner
- Comparte hash, nombre del mapa, pisos, frecuencias de materiales y conteos de entidades.
- Recibe resúmenes compartidos para el Planner y los modelos configurados.
- Usa JWT anónimos de corta duración; no incorpora credenciales de Neon.
- Mantiene aprendizaje local y edición disponibles si Neon no responde.
- La política de datos permite insertar y consultar agregados; no modificar ni borrar registros.

| Dato | Uso | Alcance compartido |
|---|---|---|
| Pisos y cobertura | Detectar zonas y niveles observados | Conteos agregados |
| Grounds y materiales | Mejorar selecciones por bioma | Frecuencias por ID |
| Entidades | Distinguir casas, spawns, NPC y tiendas | Totales por tipo |
| Procedencia | Rastrear la fuente del conocimiento | Hash y nombre del mapa |

### 🧰 MCP y reprocesamiento
- `rme_observe_map_source` registra una fuente de mapa.
- `rme_get_observation_coverage` consulta cobertura por coordenadas y pisos.
- `rme_reprocess_observation_source` vuelve a analizar una fuente JSONL.
- AI Studio y Procedural reciben evidencia agregada para fundamentar sus propuestas.

> [!TIP]
> Abre **Extras → Map Observation Inspector** para revisar cobertura y minimapa.

## 📦 Descarga y verificación

| Archivo | Descarga |
|---|---|
| Paquete Windows x64 | [RME.Alpha.AI.zip](https://github.com/ricker72/RME-Alpha-AI/releases/download/v1.0.9-alpha/RME.Alpha.AI.zip) |
| SHA-256 | [RME.Alpha.AI.zip.sha256](https://github.com/ricker72/RME-Alpha-AI/releases/download/v1.0.9-alpha/RME.Alpha.AI.zip.sha256) |

Verifica el archivo descargado en PowerShell:

```powershell
Get-FileHash .\RME.Alpha.AI.zip -Algorithm SHA256
```

## ✅ Validación de entrega
- Compilación Windows x64 mediante PyInstaller en modo onedir.
- Sincronización agregada con Neon verificada; el modo local permanece disponible.
- El paquete se genera desde `dist_current` e incluye el manual de usuario.
