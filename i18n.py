"""Centralized language preferences and translations for RME Alpha AI."""
from __future__ import annotations

import json
from pathlib import Path
from PySide6.QtCore import QSettings

LANGUAGES = {"es": "Español", "en": "English", "pt": "Português"}
DEFAULT_LANGUAGE = "es"

_TEXT = {
    "es": {"language": "Idioma", "select_language": "Selecciona el idioma de RME Alpha AI", "apply": "Aplicar", "cancel": "Cancelar", "diagnostics": "Diagnóstico", "browse": "Examinar…", "validate": "Validar", "remember": "Recordar esta ubicación", "external_control": "CONTROL EXTERNO", "mcp_server": "Servidor MCP", "launch": "▶  Iniciar", "shutdown": "■  Detener", "restart_proxy": "↻  Reiniciar proxy", "permission_gate": "Control de permisos", "plugins": "Plugins", "live_audit": "Auditoría en vivo", "client_target": "Cliente destino:", "copy_config": "Copiar configuración", "copy_command": "Copiar comando", "test_connection": "Probar conexión", "file": "Archivo", "edit": "Editar", "map": "Mapa", "select": "Seleccionar", "view": "Vista", "window": "Ventana", "floor": "Piso", "about": "Acerca de", "new": "Nuevo", "open_map": "Abrir mapa…", "save": "Guardar", "save_as": "Guardar como…", "close": "Cerrar", "undo": "Deshacer", "redo": "Rehacer", "copy": "Copiar", "paste": "Pegar", "delete": "Eliminar", "zoom_in": "Acercar", "zoom_out": "Alejar", "reset_zoom": "Restablecer zoom", "show_grid": "Mostrar cuadrícula", "go_to": "Ir a posición", "select_tool": "Seleccionar", "brush": "Pincel", "eraser": "Borrador", "move": "Mover", "preferences": "Preferencias…", "find_item": "Buscar ítem…", "replace_items": "Reemplazar ítems…", "clear_selection": "Limpiar selección", "copy_selection": "Copiar selección", "delete_selection": "Eliminar selección", "new_view": "Nueva vista", "screenshot": "Captura de pantalla…", "show_all_floors": "Mostrar todos los pisos", "show_tooltips": "Mostrar sugerencias", "show_preview": "Mostrar previsualización", "mcp_control": "HUD de control MCP", "actions_history": "Historial de acciones", "open_recent": "Abrir recientes", "locate_assets": "Ubicar assets…", "jump_brush": "Saltar al brush…", "jump_item": "Saltar al ítem…"},
    "en": {"language": "Language", "select_language": "Select the RME Alpha AI language", "apply": "Apply", "cancel": "Cancel", "diagnostics": "Diagnostics", "browse": "Browse…", "validate": "Validate", "remember": "Remember this location", "external_control": "EXTERNAL CONTROL", "mcp_server": "MCP Server", "launch": "▶  Launch", "shutdown": "■  Shutdown", "restart_proxy": "↻  Restart Proxy", "permission_gate": "Permission Gate", "plugins": "Plugins", "live_audit": "Live Audit", "client_target": "Target client:", "copy_config": "Copy configuration", "copy_command": "Copy command", "test_connection": "Test connection", "file": "File", "edit": "Edit", "map": "Map", "select": "Select", "view": "View", "window": "Window", "floor": "Floor", "about": "About", "new": "New", "open_map": "Open Map…", "save": "Save", "save_as": "Save As…", "close": "Close", "undo": "Undo", "redo": "Redo", "copy": "Copy", "paste": "Paste", "delete": "Delete", "zoom_in": "Zoom In", "zoom_out": "Zoom Out", "reset_zoom": "Reset Zoom", "show_grid": "Show Grid", "go_to": "Go to Position", "select_tool": "Select", "brush": "Brush", "eraser": "Eraser", "move": "Move", "preferences": "Preferences…"},
    "pt": {"language": "Idioma", "select_language": "Selecione o idioma do RME Alpha AI", "apply": "Aplicar", "cancel": "Cancelar", "diagnostics": "Diagnóstico", "browse": "Procurar…", "validate": "Validar", "remember": "Lembrar este local", "external_control": "CONTROLE EXTERNO", "mcp_server": "Servidor MCP", "launch": "▶  Iniciar", "shutdown": "■  Parar", "restart_proxy": "↻  Reiniciar proxy", "permission_gate": "Controle de permissões", "plugins": "Plugins", "live_audit": "Auditoria ao vivo", "client_target": "Cliente destino:", "copy_config": "Copiar configuração", "copy_command": "Copiar comando", "test_connection": "Testar conexão", "file": "Arquivo", "edit": "Editar", "map": "Mapa", "select": "Selecionar", "view": "Visualização", "window": "Janela", "floor": "Piso", "about": "Sobre", "new": "Novo", "open_map": "Abrir mapa…", "save": "Salvar", "save_as": "Salvar como…", "close": "Fechar", "undo": "Desfazer", "redo": "Refazer", "copy": "Copiar", "paste": "Colar", "delete": "Excluir", "zoom_in": "Aumentar zoom", "zoom_out": "Diminuir zoom", "reset_zoom": "Redefinir zoom", "show_grid": "Mostrar grade", "go_to": "Ir para posição", "select_tool": "Selecionar", "brush": "Pincel", "eraser": "Borracha", "move": "Mover", "preferences": "Preferências…"},
}
_LISTENERS = []

_TEXT["es"].update({"model_mode": "Modo del modelo:", "api": "API:", "prompt": "Instrucción:", "generate_proposal": "Generar propuesta", "approve": "Aprobar", "reject": "Rechazar", "tile_diff": "Diferencias de tiles:", "proposal_result": "Resultado de la propuesta:", "refresh_manifests": "Actualizar manifiestos"})
_TEXT["en"].update({"model_mode": "Model mode:", "api": "API:", "prompt": "Prompt:", "generate_proposal": "Generate Proposal", "approve": "Approve", "reject": "Reject", "tile_diff": "Tile diff:", "proposal_result": "Proposal result:", "refresh_manifests": "Refresh manifests"})
_TEXT["pt"].update({"model_mode": "Modo do modelo:", "api": "API:", "prompt": "Instrução:", "generate_proposal": "Gerar proposta", "approve": "Aprovar", "reject": "Rejeitar", "tile_diff": "Diferenças de tiles:", "proposal_result": "Resultado da proposta:", "refresh_manifests": "Atualizar manifestos"})
_TEXT["es"].update({"item_properties": "Propiedades del ítem", "tile_properties": "Propiedades del tile", "selected_item": "Ítem seleccionado", "no_item_selected": "Ningún ítem seleccionado", "complex_stack": "Pila compleja de ítems", "no_tile_selected": "Ningún tile seleccionado", "tile_metadata": "Metadatos del tile", "apply_tile_metadata": "Aplicar metadatos del tile", "apply_item_stack": "Aplicar pila de ítems", "tileset": "Tileset", "houses": "Casas", "waypoints": "Waypoints", "zones": "Zonas", "brushes": "Brushes", "add": "Añadir", "remove": "Eliminar", "import": "Importar", "export": "Exportar", "search": "Buscar", "select_exit": "Seleccionar salida", "brush_thickness": "Grosor del brush", "brush_size": "Tamaño del brush", "generation_review": "REVISIÓN DE GENERACIÓN", "comparison_layers": "Capas de comparación"})
_TEXT["en"].update({"item_properties": "Item Properties", "tile_properties": "Tile properties", "selected_item": "Selected item", "no_item_selected": "No item selected", "complex_stack": "Complex item stack", "no_tile_selected": "No tile selected", "tile_metadata": "Tile metadata", "apply_tile_metadata": "Apply tile metadata", "apply_item_stack": "Apply item stack", "tileset": "Tileset", "houses": "Houses", "waypoints": "Waypoints", "zones": "Zones", "brushes": "Brushes", "add": "Add", "remove": "Remove", "import": "Import", "export": "Export", "search": "Search", "select_exit": "Select Exit", "brush_thickness": "Brush Thickness", "brush_size": "Brush Size", "generation_review": "GENERATION REVIEW", "comparison_layers": "Comparison layers"})
_TEXT["pt"].update({"item_properties": "Propriedades do item", "tile_properties": "Propriedades do tile", "selected_item": "Item selecionado", "no_item_selected": "Nenhum item selecionado", "complex_stack": "Pilha complexa de itens", "no_tile_selected": "Nenhum tile selecionado", "tile_metadata": "Metadados do tile", "apply_tile_metadata": "Aplicar metadados do tile", "apply_item_stack": "Aplicar pilha de itens", "tileset": "Tileset", "houses": "Casas", "waypoints": "Waypoints", "zones": "Zonas", "brushes": "Brushes", "add": "Adicionar", "remove": "Remover", "import": "Importar", "export": "Exportar", "search": "Buscar", "select_exit": "Selecionar saída", "brush_thickness": "Espessura do brush", "brush_size": "Tamanho do brush", "generation_review": "REVISÃO DE GERAÇÃO", "comparison_layers": "Camadas de comparação"})
_TEXT["en"].update({"find_item": "Find Item…", "replace_items": "Replace Items…", "clear_selection": "Clear Selection", "copy_selection": "Copy Selection", "delete_selection": "Delete Selection", "new_view": "New View", "screenshot": "Screenshot…", "show_all_floors": "Show All Floors", "show_tooltips": "Show Tooltips", "show_preview": "Show Preview", "mcp_control": "MCP Control HUD", "actions_history": "Actions History", "open_recent": "Open Recent", "locate_assets": "Locate Tibia Assets…", "jump_brush": "Jump to Brush…", "jump_item": "Jump to Item…"})
_TEXT["pt"].update({"find_item": "Buscar item…", "replace_items": "Substituir itens…", "clear_selection": "Limpar seleção", "copy_selection": "Copiar seleção", "delete_selection": "Excluir seleção", "new_view": "Nova vista", "screenshot": "Captura de tela…", "show_all_floors": "Mostrar todos os pisos", "show_tooltips": "Mostrar dicas", "show_preview": "Mostrar pré-visualização", "mcp_control": "HUD de controle MCP", "actions_history": "Histórico de ações", "open_recent": "Abrir recentes", "locate_assets": "Localizar assets…", "jump_brush": "Ir para brush…", "jump_item": "Ir para item…"})
_TEXT["es"].update({"terrain_palette": "Paleta de terreno", "doodad_palette": "Paleta de adornos", "house_palette": "Paleta de casas", "monster_palette": "Paleta de monstruos", "npc_palette": "Paleta de NPCs", "waypoint_palette": "Paleta de waypoints", "zone_palette": "Paleta de zonas", "raw_palette": "Paleta RAW", "generation_review_title": "Revisión de generación", "quality_unloaded": "Calidad: no hay revisión certificada cargada", "approve_block": "Aprobar bloque seleccionado", "place_monster": "Colocar monstruo", "place_npc": "Colocar NPC"})
_TEXT["en"].update({"terrain_palette": "Terrain Palette", "doodad_palette": "Doodad Palette", "house_palette": "House Palette", "monster_palette": "Monster Palette", "npc_palette": "NPC Palette", "waypoint_palette": "Waypoint Palette", "zone_palette": "Zone Palette", "raw_palette": "RAW Palette", "generation_review_title": "Generation Review", "quality_unloaded": "Quality: no certified review loaded", "approve_block": "Approve selected block", "place_monster": "Place monster", "place_npc": "Place NPC"})
_TEXT["pt"].update({"terrain_palette": "Paleta de terreno", "doodad_palette": "Paleta de adornos", "house_palette": "Paleta de casas", "monster_palette": "Paleta de monstros", "npc_palette": "Paleta de NPCs", "waypoint_palette": "Paleta de waypoints", "zone_palette": "Paleta de zonas", "raw_palette": "Paleta RAW", "generation_review_title": "Revisão de geração", "quality_unloaded": "Qualidade: nenhuma revisão certificada carregada", "approve_block": "Aprovar bloco selecionado", "place_monster": "Colocar monstro", "place_npc": "Colocar NPC"})
_TEXT["es"].update({"house_tiles": "Tiles de casas", "spawn_monster": "Generar monstruo", "select_tileset": "Seleccionar tileset", "save_profile": "Guardar perfil del proyecto", "mapper_constraints": "Restricciones del mapper", "map_instruction": "Instrucción del mapa", "batch_output": "Salida por lotes", "add_requirement": "Añadir requisito", "clear_brief": "Limpiar resumen", "build_prompt": "Crear instrucción del Planner", "send_preview": "Enviar a previsualización de AI Studio"})
_TEXT["en"].update({"house_tiles": "House tiles", "spawn_monster": "Spawn monster", "select_tileset": "Select tileset", "save_profile": "Save project profile", "mapper_constraints": "Human mapper constraints", "map_instruction": "Map instruction", "batch_output": "Batch output", "add_requirement": "Add requirement", "clear_brief": "Clear brief", "build_prompt": "Build Planner prompt", "send_preview": "Send to AI Studio preview"})
_TEXT["pt"].update({"house_tiles": "Tiles de casas", "spawn_monster": "Gerar monstro", "select_tileset": "Selecionar tileset", "save_profile": "Salvar perfil do projeto", "mapper_constraints": "Restrições do mapper", "map_instruction": "Instrução do mapa", "batch_output": "Saída em lote", "add_requirement": "Adicionar requisito", "clear_brief": "Limpar resumo", "build_prompt": "Criar instrução do Planner", "send_preview": "Enviar para pré-visualização do AI Studio"})
_TEXT["es"].update({"no_map_loaded": "No hay un mapa cargado", "select_palette": "Selecciona una paleta", "select_tileset_prompt": "Selecciona un tileset", "saved_profile": "Guardado. Las nuevas instrucciones de CLI/AI Studio incluirán este perfil.", "locate_client": "Ubicar cliente de Tibia", "tools": "Herramientas", "place_monster": "Colocar monstruo", "place_npc": "Colocar NPC", "spawn_monster": "Generar monstruo", "spawn_npc": "Generar NPC", "stopped": "Detenido", "proxy_crashed": "Salud del proxy: ● Detenido", "client_config": "Configuración por cliente", "planner_validation_required": "El Planner y la validación certificada siguen siendo obligatorios.", "no_plugins": "No se ha habilitado ningún plugin de terceros.", "start_mcp_tooltip": "Iniciar el servidor MCP STDIO local", "stop_mcp_tooltip": "Detener el servidor MCP local", "restart_mcp_tooltip": "Reiniciar solo el proxy MCP; RME Alpha AI y el mapa permanecen abiertos", "plugin_dir_missing": "El directorio de plugins no está disponible; la carga está deshabilitada.", "no_signed_plugins": "No se encontraron manifiestos firmados. No se cargó nada.", "plugins_discoverable": "Los plugins solo se pueden descubrir; la activación permanece bloqueada hasta su validación.", "ipc_unavailable": "IPC no disponible; otra instancia podría estar usando el puerto."})
_TEXT["en"].update({"no_map_loaded": "No map loaded", "select_palette": "Select palette", "select_tileset_prompt": "Select tileset", "saved_profile": "Saved. New CLI/AI Studio prompts will include this profile.", "locate_client": "Locate Tibia Client", "tools": "Tools", "place_monster": "Place monster", "place_npc": "Place NPC", "spawn_monster": "Spawn monster", "spawn_npc": "Spawn NPC", "stopped": "Stopped", "proxy_crashed": "Proxy health: ● Crashed", "client_config": "Configuration per client", "planner_validation_required": "Planner and certified validation remain mandatory.", "no_plugins": "No third-party plugin has been enabled.", "start_mcp_tooltip": "Start the local STDIO MCP server", "stop_mcp_tooltip": "Stop the local MCP server", "restart_mcp_tooltip": "Restart only the MCP proxy; RME Alpha AI and the map remain open", "plugin_dir_missing": "Plugin directory unavailable; plugin loading is disabled.", "no_signed_plugins": "No signed plugin manifests found. Nothing is loaded.", "plugins_discoverable": "Plugins are discoverable only; activation remains fail-closed until validation is implemented.", "ipc_unavailable": "IPC unavailable; another instance may be using the port."})
_TEXT["pt"].update({"no_map_loaded": "Nenhum mapa carregado", "select_palette": "Selecione uma paleta", "select_tileset_prompt": "Selecione um tileset", "saved_profile": "Salvo. As novas instruções do CLI/AI Studio incluirão este perfil.", "locate_client": "Localizar cliente Tibia", "tools": "Ferramentas", "place_monster": "Colocar monstro", "place_npc": "Colocar NPC", "spawn_monster": "Gerar monstro", "spawn_npc": "Gerar NPC", "stopped": "Parado", "proxy_crashed": "Saúde do proxy: ● Parado", "client_config": "Configuração por cliente", "planner_validation_required": "O Planner e a validação certificada continuam obrigatórios.", "no_plugins": "Nenhum plugin de terceiros foi habilitado.", "start_mcp_tooltip": "Iniciar o servidor MCP STDIO local", "stop_mcp_tooltip": "Parar o servidor MCP local", "restart_mcp_tooltip": "Reiniciar apenas o proxy MCP; o RME Alpha AI e o mapa permanecem abertos", "plugin_dir_missing": "O diretório de plugins não está disponível; o carregamento foi desativado.", "no_signed_plugins": "Nenhum manifesto assinado foi encontrado. Nada foi carregado.", "plugins_discoverable": "Os plugins só podem ser descobertos; a ativação permanece bloqueada até a validação.", "ipc_unavailable": "IPC indisponível; outra instância pode estar usando a porta."})
for _code, _values in {
    "es": {"edit_action": "Editar", "go_to_action": "Ir a", "go_to_position": "Ir a posición", "map_position": "Posición del mapa", "floor_down": "Piso -", "floor_up": "Piso +", "ready": "Listo", "go_to": "Ir a", "cli_batch_control": "CONTROL CLI / LOTES", "controlled_output": "Salida controlada", "generate_bat": "Generar .BAT validado"},
    "en": {"edit_action": "Edit", "go_to_action": "Go To", "go_to_position": "Go to Position", "map_position": "Map position", "floor_down": "Floor -", "floor_up": "Floor +", "ready": "Ready", "go_to": "Go to", "cli_batch_control": "CLI / BATCH CONTROL", "controlled_output": "Controlled output", "generate_bat": "Generate validated .BAT"},
    "pt": {"edit_action": "Editar", "go_to_action": "Ir para", "go_to_position": "Ir para posição", "map_position": "Posição do mapa", "floor_down": "Piso -", "floor_up": "Piso +", "ready": "Pronto", "go_to": "Ir para", "cli_batch_control": "CONTROLE CLI / LOTES", "controlled_output": "Saída controlada", "generate_bat": "Gerar .BAT validado"},
}.items():
    _TEXT[_code].update(_values)
_TEXT["es"].update({"otbm_opened": "OTBM certificado abierto", "no_map": "No hay un mapa certificado abierto", "selection_committed": "Selección confirmada", "selection_cleared": "Selección limpiada", "no_selection": "No hay selección", "export_blocked": "Exportación bloqueada", "operation_failed": "Operación fallida", "mcp_stopped": "Servidor MCP detenido", "mcp_running": "Servidor MCP en ejecución", "proposal_blocked": "Propuesta bloqueada", "proposal_failed": "Propuesta fallida"})
_TEXT["en"].update({"otbm_opened": "Certified OTBM opened", "no_map": "No certified map is open", "selection_committed": "Selection committed", "selection_cleared": "Selection cleared", "no_selection": "No selection", "export_blocked": "Export blocked", "operation_failed": "Operation failed", "mcp_stopped": "MCP server stopped", "mcp_running": "MCP server running", "proposal_blocked": "Proposal blocked", "proposal_failed": "Proposal failed"})
_TEXT["pt"].update({"otbm_opened": "OTBM certificado aberto", "no_map": "Nenhum mapa certificado está aberto", "selection_committed": "Seleção confirmada", "selection_cleared": "Seleção limpa", "no_selection": "Nenhuma seleção", "export_blocked": "Exportação bloqueada", "operation_failed": "Operação falhou", "mcp_stopped": "Servidor MCP parado", "mcp_running": "Servidor MCP em execução", "proposal_blocked": "Proposta bloqueada", "proposal_failed": "Proposta falhou"})
_TEXT["es"].update({"ai_assistant": "Asistente AI", "inspect_view": "Inspeccionar vista", "ai_review": "Revisión AI", "stage_fix": "Preparar corrección", "automatic_failover": "Cambio automático", "triple_consensus": "Consenso triple", "ollama": "Ollama", "openrouter": "OpenRouter", "paxsenix": "PaxSenix", "nvidia": "Nvidia"})
_TEXT["en"].update({"ai_assistant": "AI Assistant", "inspect_view": "Inspect View", "ai_review": "AI Review", "stage_fix": "Stage Fix", "automatic_failover": "Automatic failover", "triple_consensus": "Triple consensus", "ollama": "Ollama", "openrouter": "OpenRouter", "paxsenix": "PaxSenix", "nvidia": "Nvidia"})
_TEXT["pt"].update({"ai_assistant": "Assistente AI", "inspect_view": "Inspecionar vista", "ai_review": "Revisão AI", "stage_fix": "Preparar correção", "automatic_failover": "Alternância automática", "triple_consensus": "Consenso triplo", "ollama": "Ollama", "openrouter": "OpenRouter", "paxsenix": "PaxSenix", "nvidia": "Nvidia"})

for _code, _values in {
    "es": {"preferences_title": "Preferencias", "browse": "Examinar…", "locate_assets": "Ubicar assets…", "client_directory": "Directorio del cliente:", "select_client_directory": "Seleccionar directorio del cliente", "monsters_lua": "Directorio Lua de monstruos:", "npcs_lua": "Directorio Lua de NPCs:", "select_monsters_lua": "Seleccionar directorio Lua de monstruos", "select_npcs_lua": "Seleccionar directorio Lua de NPCs"},
    "en": {"preferences_title": "Preferences", "browse": "Browse…", "locate_assets": "Locate Tibia Assets…", "client_directory": "Client directory:", "select_client_directory": "Select Client Directory", "monsters_lua": "Monsters Lua directory:", "npcs_lua": "NPCs Lua directory:", "select_monsters_lua": "Select Monsters Lua Directory", "select_npcs_lua": "Select NPCs Lua Directory"},
    "pt": {"preferences_title": "Preferências", "browse": "Procurar…", "locate_assets": "Localizar assets do Tibia…", "client_directory": "Diretório do cliente:", "select_client_directory": "Selecionar diretório do cliente", "monsters_lua": "Diretório Lua de monstros:", "npcs_lua": "Diretório Lua de NPCs:", "select_monsters_lua": "Selecionar diretório Lua de monstros", "select_npcs_lua": "Selecionar diretório Lua de NPCs"},
}.items():
    _TEXT[_code].update(_values)

for _code, _values in {
    "es": {"client_version": "Versión del cliente", "version_support": "Soporte de Versiones", "version_col_version": "Versión", "version_col_content": "Contenido", "version_col_state": "Estado", "version_state_active": "Activo", "version_state_registered": "Registrado", "version_state_missing": "No registrado", "version_state_hybrid": "Híbrido (dudantas)", "version_unknown": "Versión no identificada", "version_invalid": "Carpeta sin assets válidos", "version_none": "Sin carpeta de cliente"},
    "en": {"client_version": "Client version", "version_support": "Version Support", "version_col_version": "Version", "version_col_content": "Contents", "version_col_state": "Status", "version_state_active": "Active", "version_state_registered": "Registered", "version_state_missing": "Not registered", "version_state_hybrid": "Hybrid (dudantas)", "version_unknown": "Unidentified version", "version_invalid": "Folder without valid assets", "version_none": "No client folder"},
    "pt": {"client_version": "Versão do cliente", "version_support": "Suporte de Versões", "version_col_version": "Versão", "version_col_content": "Conteúdo", "version_col_state": "Estado", "version_state_active": "Ativo", "version_state_registered": "Registrado", "version_state_missing": "Não registrado", "version_state_hybrid": "Híbrido (dudantas)", "version_unknown": "Versão não identificada", "version_invalid": "Pasta sem assets válidos", "version_none": "Sem pasta de cliente"},
}.items():
    _TEXT[_code].update(_values)

_TEXT["es"]["palette_view_list"] = "Vista lista: Preview + ID-Nombre"
_TEXT["en"]["palette_view_list"] = "List view: Preview + ID-Name"
_TEXT["pt"]["palette_view_list"] = "Ver lista: Preview + ID-Nome"
_TEXT["es"]["palette_view_icons"] = "Vista iconos"
_TEXT["en"]["palette_view_icons"] = "Icon view"
_TEXT["pt"]["palette_view_icons"] = "Ver ícones"
_TEXT["es"]["style_profile"] = "Perfil de estilo del proyecto"
_TEXT["en"]["style_profile"] = "Project Style Profile"
_TEXT["pt"]["style_profile"] = "Perfil de estilo do projeto"
for _code, _values in {
    "es": {"material_sync_title": "Sincronizar materiales", "material_sync_open_hud": "Abrir HUD…", "material_sync_connect": "Conectar", "material_sync_api_key": "API key de Zen:", "material_sync_model": "Modelo gratuito:", "material_sync_connect_first": "Conecta la key para cargar modelos…", "material_sync_target": "Objetivo:", "material_sync_version": "Versión destino:", "material_sync_scan": "⬡ Escanear", "material_sync_confirm": "✔ Confirmar", "material_sync_discard": "✖ Descartar", "material_sync_ready": "Listo. Escanea un objetivo para ver el diff (no se escribe nada).", "material_sync_connected": "Conectado: {count} modelos gratuitos.", "material_sync_no_free_models": "Zen no devolvió modelos gratuitos con esta key.", "material_sync_scan_done": "{summary} La escritura de este objetivo llega en Fase {phase}.", "material_sync_dead_refs": "IDs muertos ({count}):", "material_sync_new_ids": "IDs nuevos sin cobertura ({count}):", "material_sync_confirm_unavailable": "La escritura por objetivo llega en su fase (1-4). Por ahora solo escaneo.", "material_sync_no_additions": "Sin altas con nombre del pack: nada que escribir.", "material_sync_written": "Escrito {path} ({count} altas, {size} bytes). Backup: {backup}", "material_sync_items_diff": "Altas:{additions} Sin nombre:{unnamed} Muertos:{dead} Renombres:{renames}", "material_sync_propose": "🤖 Proponer con IA", "material_sync_tiles_diff": "Muertos:{dead} toid1:{toid1} Nuevos:{new} Brushes desc.:{brushes}", "material_sync_tiles_written": "Escrito: {items}", "material_sync_proposed": "Propuestas válidas:{ok} Rechazadas:{bad}", "material_sync_propose_tiles_only": "Propuesta no disponible para este objetivo.", "material_sync_brush_diff": "Muertos:{dead} Vacíos:{empty} Nuevos:{new} Border refs:{borders}", "material_sync_border_diff": "Muertos:{dead} Parciales:{partial} Colgadas:{dangling} Sin borde:{uncovered}", "material_sync_reload": "↻ Recargar", "material_sync_refreshed": "Recargado {summary}", "material_sync_refresh_failed": "Recarga fallida (lo escrito queda intacto): {error}", "material_sync_restart_note": "Reinicia RME Alpha AI para ver las paletas actualizadas.", "material_sync_unexpected": "Error inesperado (cópialo a tu asistente): {error}", "material_sync_construction": "Construcción: {detail}", "material_sync_plan_ready": "Plan terminado: ahora puedes pulsar Proponer con IA.", "material_sync_copy_plan": "⧉ Copiar plan", "material_sync_paste_proposal": "📋 Pegar propuesta", "material_sync_copy_empty": "Primero pulsa Proponer con IA para generar el plan a copiar.", "material_sync_copied": "Plan copiado: pégalo a tu asistente y trae su JSON con Pegar propuesta.", "material_sync_paste_empty": "Portapapeles vacío: copia primero el JSON de la propuesta.", "material_sync_provider": "Proveedor IA:", "material_sync_model_name": "Modelo:", "material_sync_apply_renames": "Aplicar renombres (solo bloques de 1 id)", "material_sync_renames_detail": "Renombres aplicables:{applicable} · bloqueados por rango compartido:{blocked}", "material_sync_renames_applied": "Renombres aplicados: {count}.", "material_sync_excluded": "Fluidos OTB excluidos ({count}): nunca fueron appearances.", "material_sync_renames": "✎ Renombres", "material_sync_renames_items_only": "Los renombres aplican solo a items_xml.", "material_sync_renames_preview": "Renombres propuestos ({count}):", "material_sync_renames_confirm": "¿Aplicar {count} renombres? Solo cambia el atributo name.", "material_sync_renames_written": "Renombres aplicados: {count} en {path}", "material_sync_curation": "Candidatos a curación editorial ({count}): {sample}", "material_sync_working": "Trabajando… (la ventana sigue respondiendo)", "material_sync_backup_note": "Anterior respaldado en: {backup} — el .bak es tu copia de seguridad, el .xml quedó sobrescrito"},
    "en": {"material_sync_title": "Sync materials", "material_sync_open_hud": "Open HUD…", "material_sync_connect": "Connect", "material_sync_api_key": "Zen API key:", "material_sync_model": "Free model:", "material_sync_connect_first": "Connect the key to load models…", "material_sync_target": "Target:", "material_sync_version": "Target version:", "material_sync_scan": "⬡ Scan", "material_sync_confirm": "✔ Confirm", "material_sync_discard": "✖ Discard", "material_sync_ready": "Ready. Scan a target to see the diff (nothing is written).", "material_sync_connected": "Connected: {count} free models.", "material_sync_no_free_models": "Zen returned no free models for this key.", "material_sync_scan_done": "{summary} Writing for this target arrives in Phase {phase}.", "material_sync_dead_refs": "Dead refs ({count}):", "material_sync_new_ids": "New IDs without coverage ({count}):", "material_sync_confirm_unavailable": "Per-target writing arrives in its phase (1-4). Scan only for now.", "material_sync_no_additions": "No named additions from the pack: nothing to write.", "material_sync_written": "Wrote {path} ({count} additions, {size} bytes). Backup: {backup}", "material_sync_items_diff": "Additions:{additions} Unnamed:{unnamed} Dead:{dead} Renames:{renames}", "material_sync_propose": "🤖 Propose with AI", "material_sync_tiles_diff": "Dead:{dead} toid1:{toid1} New:{new} Unknown brushes:{brushes}", "material_sync_tiles_written": "Written: {items}", "material_sync_proposed": "Valid proposals:{ok} Rejected:{bad}", "material_sync_propose_tiles_only": "Proposal unavailable for this target.", "material_sync_brush_diff": "Dead:{dead} Empty:{empty} New:{new} Border refs:{borders}", "material_sync_border_diff": "Dead:{dead} Partial:{partial} Dangling:{dangling} Uncovered:{uncovered}", "material_sync_reload": "↻ Reload", "material_sync_refreshed": "Reloaded {summary}", "material_sync_refresh_failed": "Reload failed (written content intact): {error}", "material_sync_restart_note": "Restart RME Alpha AI to see the updated palettes.", "material_sync_unexpected": "Unexpected error (paste it to your assistant): {error}", "material_sync_construction": "Construction: {detail}", "material_sync_plan_ready": "Plan ready: you can now press Propose with AI.", "material_sync_copy_plan": "⧉ Copy plan", "material_sync_paste_proposal": "📋 Paste proposal", "material_sync_copy_empty": "Press Propose with AI first to generate the plan to copy.", "material_sync_copied": "Plan copied: paste it to your assistant and bring back its JSON with Paste proposal.", "material_sync_paste_empty": "Clipboard empty: copy the proposal JSON first.", "material_sync_provider": "AI provider:", "material_sync_model_name": "Model:", "material_sync_apply_renames": "Apply renames (single-id blocks only)", "material_sync_renames_detail": "Applicable renames:{applicable} · blocked by shared range:{blocked}", "material_sync_renames_applied": "Renames applied: {count}.", "material_sync_excluded": "Excluded OTB fluids ({count}): never appearances.", "material_sync_renames": "✎ Renames", "material_sync_renames_items_only": "Renames apply to items_xml only.", "material_sync_renames_preview": "Proposed renames ({count}):", "material_sync_renames_confirm": "Apply {count} renames? Only the name attribute changes.", "material_sync_renames_written": "Renames applied: {count} in {path}", "material_sync_curation": "Editorial curation candidates ({count}): {sample}", "material_sync_working": "Working… (the window stays responsive)", "material_sync_backup_note": "Previous version backed up at: {backup} — the .bak is your safety copy, the .xml was overwritten"},
    "pt": {"material_sync_title": "Sincronizar materiais", "material_sync_open_hud": "Abrir HUD…", "material_sync_connect": "Conectar", "material_sync_api_key": "Chave API do Zen:", "material_sync_model": "Modelo gratuito:", "material_sync_connect_first": "Conecte a chave para carregar modelos…", "material_sync_target": "Alvo:", "material_sync_version": "Versão destino:", "material_sync_scan": "⬡ Escanear", "material_sync_confirm": "✔ Confirmar", "material_sync_discard": "✖ Descartar", "material_sync_ready": "Pronto. Escaneie um alvo para ver o diff (nada é escrito).", "material_sync_connected": "Conectado: {count} modelos gratuitos.", "material_sync_no_free_models": "O Zen não retornou modelos gratuitos para esta chave.", "material_sync_scan_done": "{summary} A escrita deste alvo chega na Fase {phase}.", "material_sync_dead_refs": "IDs mortos ({count}):", "material_sync_new_ids": "Novos IDs sem cobertura ({count}):", "material_sync_confirm_unavailable": "A escrita por alvo chega na sua fase (1-4). Somente escaneamento por enquanto.", "material_sync_no_additions": "Sem altas com nome do pack: nada que escrever.", "material_sync_written": "Escrito {path} ({count} altas, {size} bytes). Backup: {backup}", "material_sync_items_diff": "Altas:{additions} Sem nome:{unnamed} Mortos:{dead} Renomes:{renames}", "material_sync_propose": "🤖 Propor com IA", "material_sync_tiles_diff": "Mortos:{dead} toid1:{toid1} Novos:{new} Brushes desc.:{brushes}", "material_sync_tiles_written": "Escrito: {items}", "material_sync_proposed": "Propostas válidas:{ok} Rejeitadas:{bad}", "material_sync_propose_tiles_only": "Proposta indisponível para este alvo.", "material_sync_brush_diff": "Mortos:{dead} Vazios:{empty} Novos:{new} Border refs:{borders}", "material_sync_border_diff": "Mortos:{dead} Parciais:{partial} Pendentes:{dangling} Sem borda:{uncovered}", "material_sync_reload": "↻ Recarregar", "material_sync_refreshed": "Recarregado {summary}", "material_sync_refresh_failed": "Recarga falhou (conteúdo escrito intacto): {error}", "material_sync_restart_note": "Reinicie o RME Alpha AI para ver as paletas atualizadas.", "material_sync_unexpected": "Erro inesperado (cole para seu assistente): {error}", "material_sync_construction": "Construção: {detail}", "material_sync_plan_ready": "Plano pronto: agora podes usar Propor com IA.", "material_sync_copy_plan": "⧉ Copiar plano", "material_sync_paste_proposal": "📋 Colar proposta", "material_sync_copy_empty": "Usa Propor com IA primeiro para gerar o plano.", "material_sync_copied": "Plano copiado: cole no assistente e traga o JSON com Colar proposta.", "material_sync_paste_empty": "Área de transferência vazia: copie o JSON primeiro.", "material_sync_provider": "Provedor IA:", "material_sync_model_name": "Modelo:", "material_sync_apply_renames": "Aplicar renomes (somente blocos de 1 id)", "material_sync_renames_detail": "Renomes aplicáveis:{applicable} · bloqueados por intervalo compartilhado:{blocked}", "material_sync_renames_applied": "Renomes aplicados: {count}.", "material_sync_excluded": "Fluidos OTB excluídos ({count}): nunca foram appearances.", "material_sync_renames": "✎ Renomes", "material_sync_renames_items_only": "Renomes aplicam-se apenas a items_xml.", "material_sync_renames_preview": "Renomes propostos ({count}):", "material_sync_renames_confirm": "Aplicar {count} renomes? Só o atributo name muda.", "material_sync_renames_written": "Renomes aplicados: {count} em {path}", "material_sync_curation": "Candidatos a curadoria editorial ({count}): {sample}", "material_sync_working": "Trabalhando… (a janela continua respondendo)", "material_sync_backup_note": "Anterior salvo em: {backup} — o .bak é tua cópia de segurança, o .xml foi sobrescrito"},
}.items():
    _TEXT[_code].update(_values)
_TEXT["es"].update({"generation_review_note": "Las capas son visuales y la revisión por bloque no aprueba automáticamente ninguna modificación."})
_TEXT["en"].update({"generation_review_note": "Layers are visual only, and block review never automatically approves a modification."})
_TEXT["pt"].update({"generation_review_note": "As camadas são apenas visuais, e a revisão por bloco nunca aprova automaticamente uma modificação."})

# AI Model Config translations
_TEXT["es"].update({
    "provider": "Proveedor",
    "api_keys": "Claves API",
    "advanced": "Avanzado",
    "current_model": "Modelo actual:",
    "model_capabilities": "Capacidades del modelo",
    "api_key_management": "Gestión de claves API",
    "api_key": "Clave API",
    "api_key_placeholder": "Clave API para el proveedor seleccionado",
    "quick_actions": "Acciones rápidas",
    "test_connection": "Probar conexión",
    "test_connection_tooltip": "Verifica la conectividad con el proveedor seleccionado",
    "clear_all_keys": "Borrar todas las claves",
    "clear_all_keys_tooltip": "Elimina todas las claves API guardadas",
    "provider_ollama": "Ollama",
    "provider_openrouter": "OpenRouter",
    "provider_paxsenix": "PaxSenix",
    "provider_nvidia": "Nvidia",
    "configured": "Configurado",
    "not_configured": "No configurado",
    "cap_streaming": "Streaming",
    "cap_tools": "Herramientas/Function calling",
    "cap_vision": "Visión/Imágenes",
    "cap_max_tokens": "Máx. tokens",
    "cap_models": "Modelos disponibles",
    "cap_unknown": "Capacidades desconocidas",
    "biome_role_control": "Control de roles por bioma",
    "environment": "Entorno",
    "biome_recipes": "Recetas de bioma",
    "biome_recipes_tooltip": "Muestra recetas de mapeo humano para el entorno seleccionado",
    "divide_plan_roles": "Dividir plan por roles",
    "divide_plan_roles_tooltip": "Divide el plan actual en tareas por rol entre modelos",
    "biome_output_placeholder": "Planes de bioma y asignaciones de roles aparecen aquí…",
    "biome_recipes_for": "Recetas de bioma para {env}:",
    "plan_division": "División de plan ({env}):",
    "ai_status_idle": "AI: Listo",
    "ai_status_mode_changed": "AI: Modo cambiado a {mode}",
    "ai_status_error": "AI: Error - {msg}",
    "ai_status_empty_key": "AI: Clave vacía",
    "ai_status_key_saved": "AI: Clave guardada para {provider}",
    "ai_status_testing": "AI: Probando {provider}…",
    "ai_status_connected": "AI: Conectado a {provider}",
    "ai_status_connection_failed": "AI: Conexión fallida - {msg}",
    "ai_status_keys_cleared": "AI: Todas las claves borradas",
})
_TEXT["en"].update({
    "provider": "Provider",
    "api_keys": "API Keys",
    "advanced": "Advanced",
    "current_model": "Current model:",
    "model_capabilities": "Model capabilities",
    "api_key_management": "API key management",
    "api_key": "API key",
    "api_key_placeholder": "API key for selected provider",
    "quick_actions": "Quick actions",
    "test_connection": "Test connection",
    "test_connection_tooltip": "Verify connectivity with selected provider",
    "clear_all_keys": "Clear all keys",
    "clear_all_keys_tooltip": "Remove all saved API keys",
    "provider_ollama": "Ollama",
    "provider_openrouter": "OpenRouter",
    "provider_paxsenix": "PaxSenix",
    "provider_nvidia": "Nvidia",
    "configured": "Configured",
    "not_configured": "Not configured",
    "cap_streaming": "Streaming",
    "cap_tools": "Tools/Function calling",
    "cap_vision": "Vision/Images",
    "cap_max_tokens": "Max tokens",
    "cap_models": "Available models",
    "cap_unknown": "Unknown capabilities",
    "biome_role_control": "Biome role control",
    "environment": "Environment",
    "biome_recipes": "Biome recipes",
    "biome_recipes_tooltip": "Show human-mapper biome recipes for selected environment",
    "divide_plan_roles": "Divide plan by roles",
    "divide_plan_roles_tooltip": "Divide current map plan into per-role tasks across models",
    "biome_output_placeholder": "Role assignments and biome plans appear here…",
    "biome_recipes_for": "Biome recipes for {env}:",
    "plan_division": "Plan division ({env}):",
    "ai_status_idle": "AI: Ready",
    "ai_status_mode_changed": "AI: Mode changed to {mode}",
    "ai_status_error": "AI: Error - {msg}",
    "ai_status_empty_key": "AI: Empty key",
    "ai_status_key_saved": "AI: Key saved for {provider}",
    "ai_status_testing": "AI: Testing {provider}…",
    "ai_status_connected": "AI: Connected to {provider}",
    "ai_status_connection_failed": "AI: Connection failed - {msg}",
    "ai_status_keys_cleared": "AI: All keys cleared",
})
_TEXT["pt"].update({
    "provider": "Provedor",
    "api_keys": "Chaves API",
    "advanced": "Avançado",
    "current_model": "Modelo atual:",
    "model_capabilities": "Capacidades do modelo",
    "api_key_management": "Gestão de chaves API",
    "api_key": "Chave API",
    "api_key_placeholder": "Chave API para o provedor selecionado",
    "quick_actions": "Ações rápidas",
    "test_connection": "Testar conexão",
    "test_connection_tooltip": "Verifica conectividade com o provedor selecionado",
    "clear_all_keys": "Limpar todas as chaves",
    "clear_all_keys_tooltip": "Remove todas as chaves API salvas",
    "provider_ollama": "Ollama",
    "provider_openrouter": "OpenRouter",
    "provider_paxsenix": "PaxSenix",
    "provider_nvidia": "Nvidia",
    "configured": "Configurado",
    "not_configured": "Não configurado",
    "cap_streaming": "Streaming",
    "cap_tools": "Ferramentas/Function calling",
    "cap_vision": "Visão/Imagens",
    "cap_max_tokens": "Máx. tokens",
    "cap_models": "Modelos disponíveis",
    "cap_unknown": "Capacidades desconhecidas",
    "biome_role_control": "Controle de papéis por bioma",
    "environment": "Ambiente",
    "biome_recipes": "Receitas de bioma",
    "biome_recipes_tooltip": "Mostra receitas de mapeador humano para o ambiente selecionado",
    "divide_plan_roles": "Dividir plano por papéis",
    "divide_plan_roles_tooltip": "Divide o plano atual em tarefas por papel entre modelos",
    "biome_output_placeholder": "Planos de bioma e atribuições de papéis aparecem aqui…",
    "biome_recipes_for": "Receitas de bioma para {env}:",
    "plan_division": "Divisão do plano ({env}):",
    "ai_status_idle": "AI: Pronto",
    "ai_status_mode_changed": "AI: Modo alterado para {mode}",
    "ai_status_error": "AI: Erro - {msg}",
    "ai_status_empty_key": "AI: Chave vazia",
    "ai_status_key_saved": "AI: Chave salva para {provider}",
    "ai_status_testing": "AI: Testando {provider}…",
    "ai_status_connected": "AI: Conectado a {provider}",
    "ai_status_connection_failed": "AI: Conexão falhou - {msg}",
    "ai_status_keys_cleared": "AI: Todas as chaves limpas",
})

# AI Dock translations (new tabbed layout)
_TEXT["es"].update({
    "ai_studio": "AI Studio",
    "model_config": "Config. Modelo",
    "history": "Historial",
    "prompt_placeholder": "Describe los cambios de mapa que quieres…",
    "viewport_tools": "Herramientas de vista",
    "inspect_view_tooltip": "Inspecciona el piso visible actual",
    "ai_review_tooltip": "Pide al modelo seleccionado que revise los hallazgos certificados",
    "stage_fix_tooltip": "Prepara correcciones no ambiguas como un diff visual atómico",
    "diff_type": "Tipo",
    "diff_position": "Posición",
    "diff_before": "Antes",
    "diff_after": "Después",
    "summary": "Resumen",
    "more_tiles": "tiles más",
    "diff_summary_tooltip": "El diff certificado completo permanece en staging; esta tabla es una vista previa acotada.",
    "result_placeholder": "Resultado de la propuesta aparecerá aquí…",
    "history_placeholder": "Historial de operaciones AI…",
    "completed_in": "Completado en {elapsed:.1f}s.",
    "proposal_generated": "Propuesta generada: {prompt}… ({elapsed:.1f}s)",
    "proposal_blocked_log": "Propuesta bloqueada: {msg}",
    "proposal_failed_log": "Propuesta falló: {msg}",
    "proposal_approved": "Propuesta aprobada. Cambios pasados al pipeline certificado.",
    "proposal_approved_log": "Propuesta aprobada y aplicada",
    "approval_blocked_log": "Aprobación bloqueada: {msg}",
    "proposal_rejected": "Propuesta rechazada. Mapa sin cambios.",
    "proposal_rejected_log": "Propuesta rechazada por el usuario",
    "rejection_failed": "Rechazo falló",
    "approval_failed": "Aprobación falló",
    "proposal_failed": "Propuesta falló",
    "prompt_empty_error": "Por favor, ingresa una instrucción primero.",
    "generation_in_progress": "Ya hay una propuesta AI en curso.",
    "proposal_no_active": "Propuesta completada sin una propuesta activa.",
    "proposal_unavailable": "propuesta no disponible",
    "preview_blocked": "previsualización bloqueada",
    "viewport_repair_unavailable": "Reparación de vista no disponible",
    "viewport_ai_reviewing": "Viewport AI: revisando…",
    "ai_status_generating": "AI: Generando propuesta…",
    "ai_status_analyzing": "AI: Planificador y análisis del modelo ({elapsed}s)",
    "ai_status_validating": "AI: Validando y aplicando…",
    "ai_status_provider_error": "AI: Error del proveedor",
    "ai_status_approval_error": "AI: Error de aprobación",
})
_TEXT["en"].update({
    "ai_studio": "AI Studio",
    "model_config": "Model Config",
    "history": "History",
    "prompt_placeholder": "Describe the map changes you want…",
    "viewport_tools": "Viewport Tools",
    "inspect_view_tooltip": "Inspect the current visible floor",
    "ai_review_tooltip": "Ask the selected model to review certified viewport findings",
    "stage_fix_tooltip": "Stage unambiguous repairs as an atomic visual diff",
    "diff_type": "Type",
    "diff_position": "Position",
    "diff_before": "Before",
    "diff_after": "After",
    "summary": "Summary",
    "more_tiles": "more tiles",
    "diff_summary_tooltip": "The complete certified diff remains staged; this table is a bounded preview.",
    "result_placeholder": "Proposal result will appear here…",
    "history_placeholder": "AI operation history…",
    "completed_in": "Completed in {elapsed:.1f}s.",
    "proposal_generated": "Proposal generated: {prompt}… ({elapsed:.1f}s)",
    "proposal_blocked_log": "Proposal blocked: {msg}",
    "proposal_failed_log": "Proposal failed: {msg}",
    "proposal_approved": "Proposal approved. Changes passed to certified pipeline.",
    "proposal_approved_log": "Proposal approved and applied",
    "approval_blocked_log": "Approval blocked: {msg}",
    "proposal_rejected": "Proposal rejected. Map unchanged.",
    "proposal_rejected_log": "Proposal rejected by user",
    "rejection_failed": "Rejection failed",
    "approval_failed": "Approval failed",
    "proposal_failed": "Proposal failed",
    "prompt_empty_error": "Please enter a prompt first.",
    "generation_in_progress": "An AI proposal is already running.",
    "proposal_no_active": "Proposal completed without an active proposal.",
    "proposal_unavailable": "proposal unavailable",
    "preview_blocked": "preview blocked",
    "viewport_repair_unavailable": "Viewport repair unavailable",
    "viewport_ai_reviewing": "Viewport AI: reviewing…",
    "ai_status_generating": "AI: Generating proposal…",
    "ai_status_analyzing": "AI: Planner and model analysis ({elapsed}s)",
    "ai_status_validating": "AI: Validating and applying…",
    "ai_status_provider_error": "AI: Provider error",
    "ai_status_approval_error": "AI: Approval error",
})
_TEXT["pt"].update({
    "ai_studio": "AI Studio",
    "model_config": "Config. Modelo",
    "history": "Histórico",
    "prompt_placeholder": "Descreva as alterações de mapa que deseja…",
    "viewport_tools": "Ferramentas de vista",
    "inspect_view_tooltip": "Inspeciona o piso visível atual",
    "ai_review_tooltip": "Peça ao modelo selecionado para revisar achados certificados",
    "stage_fix_tooltip": "Prepara correções não ambíguas como um diff visual atômico",
    "diff_type": "Tipo",
    "diff_position": "Posição",
    "diff_before": "Antes",
    "diff_after": "Depois",
    "summary": "Resumo",
    "more_tiles": "tiles a mais",
    "diff_summary_tooltip": "O diff certificado completo permanece em staging; esta tabela é uma prévia limitada.",
    "result_placeholder": "Resultado da proposta aparecerá aqui…",
    "history_placeholder": "Histórico de operações AI…",
    "completed_in": "Concluído em {elapsed:.1f}s.",
    "proposal_generated": "Proposta gerada: {prompt}… ({elapsed:.1f}s)",
    "proposal_blocked_log": "Proposta bloqueada: {msg}",
    "proposal_failed_log": "Proposta falhou: {msg}",
    "proposal_approved": "Proposta aprovada. Alterações passadas ao pipeline certificado.",
    "proposal_approved_log": "Proposta aprovada e aplicada",
    "approval_blocked_log": "Aprovação bloqueada: {msg}",
    "proposal_rejected": "Proposta rejeitada. Mapa inalterado.",
    "proposal_rejected_log": "Proposta rejeitada pelo usuário",
    "rejection_failed": "Rejeição falhou",
    "approval_failed": "Aprovação falhou",
    "proposal_failed": "Proposta falhou",
    "prompt_empty_error": "Por favor, insira uma instrução primeiro.",
    "generation_in_progress": "Já há uma proposta AI em andamento.",
    "proposal_no_active": "Proposta concluída sem proposta ativa.",
    "proposal_unavailable": "proposta indisponível",
    "preview_blocked": "pré-visualização bloqueada",
    "viewport_repair_unavailable": "Reparo de vista indisponível",
    "viewport_ai_reviewing": "Viewport AI: revisando…",
    "ai_status_generating": "AI: Gerando proposta…",
    "ai_status_analyzing": "AI: Planner e análise do modelo ({elapsed}s)",
    "ai_status_validating": "AI: Validando e aplicando…",
    "ai_status_provider_error": "AI: Erro do provedor",
    "ai_status_approval_error": "AI: Erro de aprovação",
})

# Style Profile translations
_TEXT["es"].update({
    "style_profiles": "Perfiles CipSoft",
    "style_profile_header": "Perfiles de estilo CipSoft — DNA de diseño de áreas reales de Tibia. Selecciona uno o varios para generar mapas con calidad de mapper humano.",
    "style_profile_list": "Perfiles disponibles",
    "style_profile_info_placeholder": "Selecciona un perfil para ver su DNA de diseño…",
    "style_generation_options": "Opciones de generación",
    "style_blend_mode": "Mezclar estilos seleccionados",
    "style_blend_mode_tooltip": "Combina múltiples perfiles en un mapa coherente con transiciones suaves",
    "style_use_canonical_coords": "Usar coordenadas canónicas del world.otbm",
    "style_use_canonical_coords_tooltip": "Ancla el mapa en las coordenadas reales de CipSoft para consistencia",
    "style_include_landmarks": "Incluir landmarks requeridos",
    "style_include_landmarks_tooltip": "Asegura que el mapa incluya puntos de referencia clave (templos, jefes, etc.)",
    "style_quick_actions": "Acciones rápidas",
    "style_apply_to_prompt": "Aplicar a prompt",
    "style_apply_to_prompt_tooltip": "Inserta el DNA de diseño en el prompt de AI Studio",
    "style_generate_from_profile": "Generar desde perfil",
    "style_generate_from_profile_tooltip": "Genera un mapa completo directamente desde el perfil seleccionado",
    "style_no_profile_selected": "Ningún perfil seleccionado",
    "style_applied_to_prompt": "Aplicado {count} perfil(es) al prompt",
})
_TEXT["en"].update({
    "style_profiles": "CipSoft Profiles",
    "style_profile_header": "CipSoft Style Profiles — Design DNA from real Tibia areas. Select one or more to generate maps with human-mapper quality.",
    "style_profile_list": "Available Profiles",
    "style_profile_info_placeholder": "Select a profile to view its design DNA…",
    "style_generation_options": "Generation Options",
    "style_blend_mode": "Blend selected styles",
    "style_blend_mode_tooltip": "Combine multiple profiles into a cohesive map with smooth transitions",
    "style_use_canonical_coords": "Use canonical world.otbm coordinates",
    "style_use_canonical_coords_tooltip": "Anchor map at real CipSoft coordinates for consistency",
    "style_include_landmarks": "Include required landmarks",
    "style_include_landmarks_tooltip": "Ensure map includes key reference points (temples, bosses, etc.)",
    "style_quick_actions": "Quick Actions",
    "style_apply_to_prompt": "Apply to Prompt",
    "style_apply_to_prompt_tooltip": "Insert design DNA into AI Studio prompt",
    "style_generate_from_profile": "Generate from Profile",
    "style_generate_from_profile_tooltip": "Generate a complete map directly from selected profile",
    "style_no_profile_selected": "No profile selected",
    "style_applied_to_prompt": "Applied {count} profile(s) to prompt",
})
_TEXT["pt"].update({
    "style_profiles": "Perfis CipSoft",
    "style_profile_header": "Perfis de Estilo CipSoft — DNA de design de áreas reais do Tibia. Selecione um ou mais para gerar mapas com qualidade de mapper humano.",
    "style_profile_list": "Perfis Disponíveis",
    "style_profile_info_placeholder": "Selecione um perfil para ver seu DNA de design…",
    "style_generation_options": "Opções de Geração",
    "style_blend_mode": "Misturar estilos selecionados",
    "style_blend_mode_tooltip": "Combina múltiplos perfis em um mapa coerente com transições suaves",
    "style_use_canonical_coords": "Usar coordenadas canônicas do world.otbm",
    "style_use_canonical_coords_tooltip": "Ancorar o mapa nas coordenadas reais da CipSoft para consistência",
    "style_include_landmarks": "Incluir landmarks requeridos",
    "style_include_landmarks_tooltip": "Garante que o mapa inclua pontos de referência chave (templos, chefes, etc.)",
    "style_quick_actions": "Ações Rápidas",
    "style_apply_to_prompt": "Aplicar ao Prompt",
    "style_apply_to_prompt_tooltip": "Insere o DNA de design no prompt do AI Studio",
    "style_generate_from_profile": "Gerar do Perfil",
    "style_generate_from_profile_tooltip": "Gera um mapa completo diretamente do perfil selecionado",
    "style_no_profile_selected": "Nenhum perfil selecionado",
    "style_applied_to_prompt": "Aplicado {count} perfil(is) ao prompt",
})

_TEXT["es"].update({"position": "Posición", "flags": "Flags", "house_id": "ID de casa", "zone": "Zona", "walkable": "Transitable", "protection_zone": "Zona de protección", "no_pvp": "Sin PvP", "no_logout": "Sin logout", "pvp_zone": "Zona PvP", "item": "Ítem", "action_id": "ID de acción", "unique_id": "ID único", "text": "Texto", "description": "Descripción"})
_TEXT["en"].update({"position": "Position", "flags": "Flags", "house_id": "House ID", "zone": "Zone", "walkable": "Walkable", "protection_zone": "Protection zone", "no_pvp": "No PvP", "no_logout": "No logout", "pvp_zone": "PvP zone", "item": "Item", "action_id": "Action ID", "unique_id": "Unique ID", "text": "Text", "description": "Description"})
_TEXT["pt"].update({"position": "Posição", "flags": "Flags", "house_id": "ID da casa", "zone": "Zona", "walkable": "Transitável", "protection_zone": "Zona de proteção", "no_pvp": "Sem PvP", "no_logout": "Sem logout", "pvp_zone": "Zona PvP", "item": "Item", "action_id": "ID de ação", "unique_id": "ID único", "text": "Texto", "description": "Descrição"})
for _code, _values in {"es": {"current_floor": "Piso actual", "map_size": "Tamaño del mapa", "floors": "Pisos", "source": "Origen", "size": "Tamaño", "validation": "Validación"}, "en": {"current_floor": "Current floor", "map_size": "Map size", "floors": "Floors", "source": "Source", "size": "Size", "validation": "Validation"}, "pt": {"current_floor": "Piso atual", "map_size": "Tamanho do mapa", "floors": "Pisos", "source": "Origem", "size": "Tamanho", "validation": "Validação"}}.items():
    _TEXT[_code].update(_values)

_ACTION_KEYS = {
    "Find Item...": "find_item", "Find Item…": "find_item", "Replace Items...": "replace_items",
    "Clear Selection": "clear_selection", "Copy Selection": "copy_selection", "Delete Selection": "delete_selection",
    "New View": "new_view", "Screenshot...": "screenshot", "Show All Floors": "show_all_floors",
    "Show Tooltips": "show_tooltips", "Show Preview": "show_preview", "MCP Control HUD": "mcp_control",
    "Actions History": "actions_history", "Open Recent": "open_recent", "Locate Tibia Assets...": "locate_assets",
    "Jump to Brush...": "jump_brush", "Jump to Item...": "jump_item", "Locate Tibia Client": "locate_client", "Tools": "tools", "Place monster": "place_monster", "Place NPC": "place_npc", "Spawn monster": "spawn_monster", "Spawn NPC": "spawn_npc",
    "Model mode:": "model_mode", "API:": "api", "Prompt:": "prompt", "Generate Proposal": "generate_proposal", "Approve": "approve", "Reject": "reject", "Tile diff:": "tile_diff", "Proposal result:": "proposal_result", "Save": "save", "Browse...": "browse", "Refresh manifests": "refresh_manifests", "AI Assistant": "ai_assistant", "Inspect View": "inspect_view", "AI Review": "ai_review", "Stage Fix": "stage_fix", "Automatic failover": "automatic_failover", "Triple consensus": "triple_consensus", "Ollama": "ollama", "OpenRouter": "openrouter", "PaxSenix": "paxsenix",
    "Item Properties": "item_properties", "Tile properties": "tile_properties", "Selected item": "selected_item", "No item selected": "no_item_selected", "Complex item stack": "complex_stack", "No tile selected": "no_tile_selected", "Tile metadata": "tile_metadata", "Apply tile metadata": "apply_tile_metadata", "Apply item stack": "apply_item_stack", "Tileset": "tileset", "Houses": "houses", "Waypoints": "waypoints", "Zones": "zones", "Brushes": "brushes", "Add": "add", "Remove": "remove", "Import": "import", "Export": "export", "Search": "search", "Select Exit": "select_exit", "Brush Thickness": "brush_thickness", "Brush Size": "brush_size", "Comparison layers": "comparison_layers", "Terrain Palette": "terrain_palette", "Doodad Palette": "doodad_palette", "House Palette": "house_palette", "Monster Palette": "monster_palette", "Npc Palette": "npc_palette", "Waypoint Palette": "waypoint_palette", "Zone Palette": "zone_palette", "RAW Palette": "raw_palette", "Generation Review": "generation_review_title", "GENERATION REVIEW · HUMAN ASSISTED": "generation_review", "Quality: no certified review loaded": "quality_unloaded", "Approve selected block": "approve_block", "Place monster": "place_monster", "Place NPC": "place_npc", "House tiles": "house_tiles", "Spawn monster": "spawn_monster", "Select tileset": "select_tileset", "Save project profile": "save_profile", "Human mapper constraints": "mapper_constraints", "Map instruction": "map_instruction", "Batch output": "batch_output", "Add requirement": "add_requirement", "Clear brief": "clear_brief", "Build Planner prompt": "build_prompt", "Send to AI Studio preview": "send_preview", "Edit": "edit_action", "Go To": "go_to_action", "Go to Position": "go_to_position", "Map position": "map_position", "Floor -": "floor_down", "Floor +": "floor_up", "Ready": "ready", "Delete": "delete", "CLI / BATCH CONTROL": "cli_batch_control", "Controlled output": "controlled_output", "Generate validated .BAT": "generate_bat", "Generate validated BAT": "generate_bat", "No map loaded": "no_map_loaded", "Select palette": "select_palette", "Select tileset": "select_tileset_prompt", "Saved. New CLI/AI Studio prompts will include this profile.": "saved_profile",
}
_MESSAGE_KEYS = {
    "Certified OTBM opened": "otbm_opened", "No certified map is open": "no_map", "Selection committed": "selection_committed", "Selection cleared": "selection_cleared", "No selection": "no_selection", "Export blocked": "export_blocked", "Operation failed": "operation_failed", "MCP server stopped": "mcp_stopped", "MCP server running": "mcp_running", "Proposal blocked": "proposal_blocked", "Proposal failed": "proposal_failed", "No item selected": "no_item_selected", "No tile selected": "no_tile_selected", "Plugin directory unavailable; plugin loading is disabled.": "plugin_dir_missing", "No signed plugin manifests found. Nothing is loaded.": "no_signed_plugins", "Plugins are discoverable only; activation remains fail-closed until validation is implemented.": "plugins_discoverable", "IPC unavailable; another instance may be using the port.": "ipc_unavailable",
}


def language() -> str:
    value = str(QSettings("Agente RME", "RME Workspace").value("ui/language", DEFAULT_LANGUAGE))
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def set_language(value: str) -> None:
    if value not in LANGUAGES:
        raise ValueError(f"Unsupported language: {value}")
    QSettings("Agente RME", "RME Workspace").setValue("ui/language", value)
    for listener in tuple(_LISTENERS):
        try:
            listener(value)
        except Exception:
            pass


def register_language_listener(listener) -> None:
    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def tr(key: str, fallback: str | None = None) -> str:
    return _TEXT.get(language(), _TEXT[DEFAULT_LANGUAGE]).get(key, fallback or key)


def translate_action_text(text: str) -> str:
    clean = text.replace("&", "")
    key = _ACTION_KEYS.get(clean)
    if key is None:
        # Widgets created with tr(...) may currently contain a translated
        # value instead of the original English source. Resolve that value
        # back to its stable catalog key so language changes remain reversible.
        for candidate, values in _TEXT.items():
            for translated_key, translated_value in values.items():
                if translated_value == clean:
                    key = translated_key
                    break
            if key is not None:
                break
    return tr(key, text) if key else text


def translate_message(text: str) -> str:
    """Translate stable runtime prefixes while preserving IDs and details."""
    result = str(text)
    for source, key in _MESSAGE_KEYS.items():
        if source in result:
            result = result.replace(source, tr(key, source))
    return result
