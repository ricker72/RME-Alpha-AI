# Reporte skill.secrets_scan

- **Skill:** skill.secrets_scan v0.1.0
- **Timestamp:** 20261203T041745Z
- **Raíz escaneada:** C:\Users\samatha\OneDrive\Desktop\RME Alpha AI

## Resumen

- Archivos escaneados: 821
- Hallazgos totales: 172
- Críticos: 33
- Altos: 30
- Medios: 0
- Bajos: 0
- Info: 109

## Hallazgos

| Archivo:Línea | Patrón | Severidad | Coincidencia (truncada) |
|---------------|--------|-----------|-------------------------|
| .github\workflows\build.yml:26 | aws_secret | CRÍTICO | `11bd71901bbe5b1630ceea73d27597364b9af6e7` |
| .github\workflows\build.yml:29 | aws_secret | CRÍTICO | `0b93645e9fea7318ecaed2b0948ae9ac8e3179b4` |
| .github\workflows\build.yml:34 | aws_secret | CRÍTICO | `0c45773b6231be89c8174a6b371248b9320c06b5` |
| .github\workflows\build.yml:60 | aws_secret | CRÍTICO | `b4b15b8c6c6ba21bc03ef69bee90a5546250d3e3` |
| .github\workflows\ci.yml:21 | aws_secret | CRÍTICO | `11bd71901bbe5b1630ceea73d27597364b9af6e7` |
| .github\workflows\ci.yml:24 | aws_secret | CRÍTICO | `0b93645e9fea7318ecaed2b0948ae9ac8e3179b4` |
| .github\workflows\ci.yml:29 | aws_secret | CRÍTICO | `0c45773b6231be89c8174a6b371248b9320c06b5` |
| .github\workflows\ci.yml:57 | aws_secret | CRÍTICO | `e2b1023b6ad2290d0756090f573017e9cd5108a0` |
| .github\workflows\release.yml:19 | aws_secret | CRÍTICO | `11bd71901bbe5b1630ceea73d27597364b9af6e7` |
| .github\workflows\release.yml:22 | aws_secret | CRÍTICO | `0b93645e9fea7318ecaed2b0948ae9ac8e3179b4` |
| .github\workflows\release.yml:36 | aws_secret | CRÍTICO | `de2c0eb89ae209790204237116339614b9b63115` |
| .github\workflows\security.yml:20 | aws_secret | CRÍTICO | `11bd71901bbe5b1630ceea73d27597364b9af6e7` |
| .github\workflows\security.yml:23 | aws_secret | CRÍTICO | `0b93645e9fea7318ecaed2b0948ae9ac8e3179b4` |
| .github\workflows\security.yml:44 | aws_secret | CRÍTICO | `3f980f19e1bccb85729f2760928edd049bd1f1fc` |
| .pytest_cache\README.md:8 | endpoint_url | INFO | `https://docs.pytest.org/en/stable/how-to/cache.html)` |
| docs\AUDIT_REPORT.md:39 | endpoint_url | INFO | `https://api.paxsenix.org/v1/chat/completions` |
| docs\AUDIT_REPORT.md:41 | endpoint_url | INFO | `https://api.github.com/repos/ricker72/RME-Alpha-AI/releases/latest` |
| docs\AUDIT_REPORT.md:43 | endpoint_url | INFO | `https://api.mistral.ai/v1` |
| docs\AUDIT_REPORT.md:43 | endpoint_url | INFO | `https://api.cerebras.ai/v1`` |
| docs\AUDIT_REPORT.md:43 | endpoint_url | INFO | `https://api.llm7.io/v1`` |
| docs\AUDIT_REPORT.md:43 | endpoint_url | INFO | `https://integrate.api.nvidia.com/v1`` |
| docs\AUDIT_REPORT.md:44 | endpoint_url | INFO | `https://opencode.ai/zen/v1` |
| docs\AUDIT_REPORT.md:108 | ip_address | INFO | `127.0.0.1` |
| docs\RME_ALPHA_AI_MCP_INTEGRATION.md:52 | ip_address | INFO | `127.0.0.1` |
| docs\RME_ALPHA_AI_MCP_INTEGRATION.md:155 | ip_address | INFO | `127.0.0.1` |
| mainwindow.py:149 | endpoint_url | INFO | `https://github.com/ricker72` |
| MANUAL_USUARIO.md:93 | api_key | ALTO | `API_KEY = "SU_CLAVE_LOCAL"` |
| MANUAL_USUARIO.md:94 | api_key | ALTO | `API_KEY = "SU_CLAVE_LOCAL"` |
| MANUAL_USUARIO.md:95 | api_key | ALTO | `API_KEY = "SU_CLAVE_LOCAL"` |
| MANUAL_USUARIO.md:101 | ip_address | INFO | `127.0.0.1` |
| MANUAL_USUARIO.md:101 | endpoint_url | INFO | `http://127.0.0.1:11434` |
| MANUAL_USUARIO.md:108 | endpoint_url | INFO | `https://servidor-compatible.example/v1` |
| mcp_server.py:1603 | ip_address | INFO | `127.0.0.1` |
| mcp_server.py:1609 | token | ALTO | `token = os.environ.get` |
| mcp_server.py:1612 | token | ALTO | `token = read_ephemeral` |
| panels\ai_dock.py:134 | api_key | ALTO | `api_key = QLineEdit` |
| panels\animation_inspector_hud.py:514 | token | ALTO | `token = token.strip` |
| panels\live_hud.py:72 | ip_address | INFO | `127.0.0.1` |
| panels\mcp_control_dock.py:225 | ip_address | INFO | `127.0.0.1` |
| panels\mcp_control_dock.py:230 | ip_address | INFO | `127.0.0.1` |
| panels\mcp_control_dock.py:232 | ip_address | INFO | `127.0.0.1` |
| panels\mcp_control_dock.py:250 | ip_address | INFO | `127.0.0.1` |
| panels\mcp_control_dock.py:251 | ip_address | INFO | `127.0.0.1` |
| panels\mcp_control_dock.py:393 | ip_address | INFO | `127.0.0.1` |
| panels\npc_maker_hud.py:3 | endpoint_url | INFO | `https://github.com/ricker72/Npc-Maker` |
| panels\script_creator_hud.py:3 | endpoint_url | INFO | `https://github.com/ricker72/Npc-Maker` |
| panels\script_creator_hud.py:216 | endpoint_url | INFO | `https://…/v1/chat/completions` |
| panels\tile_diagnostic_hud.py:309 | token | ALTO | `token = token.strip` |
| PROJECT_ARCHITECTURE_ANALYSIS.md:34 | ip_address | INFO | `127.0.0.1` |
| PROJECT_ARCHITECTURE_ANALYSIS.md:97 | ip_address | INFO | `127.0.0.1` |
| README.md:5 | endpoint_url | INFO | `https://img.shields.io/badge/version-v1.0.5--alpha-blue?style=for-the-badge&logo=github)](ReleaseNotes.md)` |
| README.md:6 | endpoint_url | INFO | `https://img.shields.io/badge/license-MIT-green?style=for-the-badge)](LICENSE)` |
| README.md:7 | endpoint_url | INFO | `https://img.shields.io/badge/python-3.11+-yellow?style=for-the-badge&logo=python&logoColor=white)](https://www.python.or` |
| README.md:8 | endpoint_url | INFO | `https://img.shields.io/badge/PySide6-6.8+-orange?style=for-the-badge&logo=qt&logoColor=white)](https://doc.qt.io/qtforpy` |
| README.md:9 | endpoint_url | INFO | `https://img.shields.io/badge/status-active_development-brightgreen?style=for-the-badge)](ReleaseNotes.md)` |
| README.md:10 | endpoint_url | INFO | `https://img.shields.io/badge/client-15.33.8f27df-6a5cff?style=for-the-badge)](ReleaseNotes.md)` |
| README.md:11 | endpoint_url | INFO | `https://img.shields.io/badge/privacy-100%25_local-brightgreen?style=for-the-badge&logo=shield)](ReleaseNotes.md)` |
| README.md:19 | endpoint_url | INFO | `https://github.com/user-attachments/assets/f301706d-a9fc-43c1-b30b-228c73e079d2` |
| README.md:64 | endpoint_url | INFO | `https://ejemplo.com/miniatura.jpg)](https://www.image2url.com/r2/default/videos/1784798715343-bbcb278a-c6a2-4b6f-9879-5d` |
| README.md:66 | endpoint_url | INFO | `https://github.com/user-attachments/assets/aa529d8c-914b-4d83-b92a-213f65fdfc56` |
| README.md:291 | endpoint_url | INFO | `https://github.com/user-attachments/assets/acce6923-3ab9-4996-a912-299e23dd12b0` |
| README.md:339 | endpoint_url | INFO | `https://github.com/user-attachments/assets/4abe2a8c-b96f-4503-8709-76016f89cdbb` |
| README.md:358 | endpoint_url | INFO | `https://github.com/ricker72)**` |
| README.md:362 | endpoint_url | INFO | `https://github.com/ricker72` |
| README.md:363 | endpoint_url | INFO | `https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white` |
| README.md:365 | endpoint_url | INFO | `https://ricker72.github.io` |
| README.md:366 | endpoint_url | INFO | `https://img.shields.io/badge/Portfolio-000000?style=for-the-badge&logo=About.me&logoColor=white` |
| ReleaseNotes.md:5 | endpoint_url | INFO | `https://img.shields.io/badge/version-v1.0.5--alpha-blue?style=for-the-badge)` |
| ReleaseNotes.md:6 | endpoint_url | INFO | `https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge)` |
| ReleaseNotes.md:7 | endpoint_url | INFO | `https://img.shields.io/badge/status-prerelease-orange?style=for-the-badge)` |
| ReleaseNotes.md:118 | aws_secret | CRÍTICO | `readable/writeable/allowDistRead/maxText` |
| ReleaseNotes.md:269 | endpoint_url | INFO | `https://github.com/dudantas/tibia-client/releases).` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `f26ffac2a16370fac86e86e68afc5e997b3467f3` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `ee339aff5b3cb38289287ff25cec261d8d2790e6` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `dc4f4c01e3701c77877c67895168e43998370461` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `e8a12a674c42b8383b7205a42146efe7976f4bea` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `2dfa943b548472a1ddc7bc5afe97945bc75e14f1` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `501594e860be8a531ca465ae6e7638da05e3a4d5` |
| resources\asset_versions.json:1 | aws_secret | CRÍTICO | `fedd91264b6f107851d1ca1086978de66212a981` |
| resources\npc_maker\ATTRIBUTION.md:1 | endpoint_url | INFO | `https://github.com/ricker72/Npc-Maker` |
| resources\npc_maker\ATTRIBUTION.md:12 | endpoint_url | INFO | `https://github.com/Levi999x/15.x-with-8.60` |
| resources\script_creator\ATTRIBUTION.md:1 | endpoint_url | INFO | `https://github.com/ricker72/Npc-Maker` |
| resources\script_creator\ATTRIBUTION.md:6 | endpoint_url | INFO | `https://github.com/zimbadev/crystalserver,` |
| resources\script_creator\ATTRIBUTION.md:12 | endpoint_url | INFO | `https://api.paxsenix.org/v1/chat/completions,` |
| resources\script_creator\system_prompt.txt:2 | endpoint_url | INFO | `https://github.com/zimbadev/crystalserver),` |
| resources\script_creator\system_prompt.txt:99 | aws_secret | CRÍTICO | `lookType/lookHead/lookBody/lookLegs/look` |
| rme_batch_cli.py:176 | token | ALTO | `token = os.environ.get` |
| rme_batch_cli.py:181 | token | ALTO | `token = read_ephemeral` |
| rme_batch_cli.py:195 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:37 | ip_address | INFO | `127.0.0.1` |
| rme_cli.py:84 | ip_address | INFO | `127.0.0.1` |
| rme_cli.py:101 | token | ALTO | `token = os.environ.get` |
| rme_cli.py:106 | token | ALTO | `token = read_ephemeral` |
| rme_cli.py:241 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:264 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:286 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:308 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:330 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:353 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:371 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:389 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:411 | token | ALTO | `token = _resolve_token` |
| rme_cli.py:497 | token | ALTO | `token = _resolve_token` |
| scripts\goal.py:103 | password | ALTO | `pass: {turns[1]` |
| tests\test_animation_legacyx_parity.py:3 | aws_secret | CRÍTICO | `master/SharpMapTracker/Viewport/SpriteAn` |
| tests\test_asset_versions.py:38 | aws_secret | CRÍTICO | `dc4f4c01e3701c77877c67895168e43998370461` |
| tests\test_asset_versions.py:76 | aws_secret | CRÍTICO | `fedd91264b6f107851d1ca1086978de66212a981` |
| tests\test_material_sync_fase5.py:18 | aws_secret | CRÍTICO | `terrain/doodad/items/houses/creatures/np` |
| tests\test_material_sync_fase7.py:29 | endpoint_url | INFO | `https://api.mistral.ai/v1` |
| tests\test_material_sync_fase7.py:32 | endpoint_url | INFO | `https://api.cerebras.ai/v1` |
| tests\test_material_sync_fase7.py:34 | endpoint_url | INFO | `https://api.llm7.io/v1` |
| tests\test_material_sync_fase7.py:36 | endpoint_url | INFO | `https://integrate.api.nvidia.com/v1` |
| tests\test_material_sync_fase7.py:82 | endpoint_url | INFO | `https://api.mistral.ai/v1/chat/completions` |
| tests\test_material_sync_fase7.py:112 | endpoint_url | INFO | `https://integrate.api.nvidia.com/v1/chat/completions` |
| tests\test_parity_live_stage4.py:52 | ip_address | INFO | `127.0.0.1` |
| tests\test_parity_live_stage4.py:59 | ip_address | INFO | `127.0.0.1` |
| tests\test_parity_live_stage9.py:23 | ip_address | INFO | `127.0.0.1` |
| tests\test_parity_live_stage9.py:24 | ip_address | INFO | `127.0.0.1` |
| tests\test_parity_renderer_stage3.py:1 | aws_secret | CRÍTICO | `display/overlay/graphics/light/art/dcbut` |
| tests\test_parity_stage1.py:76 | ip_address | INFO | `127.0.0.1` |
| tests\test_parity_system_stage6.py:1 | aws_secret | CRÍTICO | `application/action/selection/lua/templat` |
| tests\test_script_creator.py:33 | endpoint_url | INFO | `https://api.paxsenix.org/v1/chat/completions` |
| tests\test_script_creator.py:43 | endpoint_url | INFO | `https://x.test/v1/chat/completions` |
| tests\test_script_creator.py:45 | endpoint_url | INFO | `https://x.test/v1/chat/completions` |
| tests\test_script_creator.py:57 | endpoint_url | INFO | `https://api.anthropic.com/v1/messages` |
| tests\test_script_creator.py:68 | endpoint_url | INFO | `https://example.test/models` |
| tests\test_script_creator.py:70 | endpoint_url | INFO | `https://example.test/models/gemini-2.0-flash:generateContent` |
| tests\test_script_creator.py:114 | endpoint_url | INFO | `https://api.deepseek.com/chat/completions` |
| tests\test_script_creator.py:126 | endpoint_url | INFO | `https://x` |
| tests\test_script_creator.py:156 | endpoint_url | INFO | `https://x.test/v1` |
| tests\test_script_creator.py:172 | endpoint_url | INFO | `https://x` |
| tests\test_script_creator.py:201 | endpoint_url | INFO | `https://x.test/v1` |
| tests\test_script_creator.py:204 | endpoint_url | INFO | `https://x.test/v1` |
| tests\test_version_materials.py:53 | aws_secret | CRÍTICO | `2dfa943b548472a1ddc7bc5afe97945bc75e14f1` |
| tools\mcp_server\server.py:144 | ip_address | INFO | `127.0.0.1` |
| tools\mcp_server\server.py:145 | ip_address | INFO | `127.0.0.1` |
| tools\mcp_server\server.py:145 | endpoint_url | INFO | `http://127.0.0.1:{port}` |
| viewport\map_scene.py:1598 | password | ALTO | `pass = max(0,` |
| workspace_core\adapter.py:87 | aws_secret | CRÍTICO | `writeable/readable/allowDistRead/maxText` |
| workspace_core\editor\iomap_otbm.py:3 | endpoint_url | INFO | `https://github.com/opentibiabr/remeres-map-editor/blob/main/source/iomap_otbm.h` |
| workspace_core\editor\neighbor_aware_commit.py:81 | password | ALTO | `pass={passes}"` |
| workspace_core\editor\viewport_visual_feedback.py:122 | password | ALTO | `PASS: {len(chunk_keys)}` |
| workspace_core\hybrid_assets.py:12 | endpoint_url | INFO | `https://github.com/dudantas/tibia-client/releases` |
| workspace_core\live.py:207 | ip_address | INFO | `127.0.0.1` |
| workspace_core\lua\api.py:6 | aws_secret | CRÍTICO | `pos/ground/items/addItem/removeItem/setG` |
| workspace_core\material_sync\providers.py:50 | endpoint_url | INFO | `https://opencode.ai/zen/v1` |
| workspace_core\material_sync\providers.py:56 | endpoint_url | INFO | `https://api.mistral.ai/v1` |
| workspace_core\material_sync\providers.py:64 | endpoint_url | INFO | `https://api.cerebras.ai/v1` |
| workspace_core\material_sync\providers.py:68 | endpoint_url | INFO | `https://api.cerebras.ai/public/v1/models` |
| workspace_core\material_sync\providers.py:72 | endpoint_url | INFO | `https://api.llm7.io/v1` |
| workspace_core\material_sync\providers.py:76 | endpoint_url | INFO | `https://api.llm7.io/v1/models` |
| workspace_core\material_sync\providers.py:81 | endpoint_url | INFO | `https://integrate.api.nvidia.com/v1` |
| workspace_core\material_sync\zen_client.py:10 | endpoint_url | INFO | `https://opencode.ai/docs/zen/` |
| workspace_core\material_sync\zen_client.py:20 | endpoint_url | INFO | `https://opencode.ai/zen/v1` |
| workspace_core\material_sync\zen_client.py:21 | api_key | ALTO | `API_KEY = "OPENCODE_ZEN_API_KEY"` |
| workspace_core\npc_maker.py:3 | endpoint_url | INFO | `https://github.com/ricker72/Npc-Maker` |
| workspace_core\rendering\tile_renderer.py:906 | aws_secret | CRÍTICO | `hooks/moveables/pickupables/avoidables/t` |
| workspace_core\script_creator.py:3 | endpoint_url | INFO | `https://github.com/ricker72/Npc-Maker` |
| workspace_core\script_creator.py:61 | endpoint_url | INFO | `https://api.paxsenix.org/v1/chat/completions` |
| workspace_core\script_creator.py:63 | api_key | ALTO | `API_KEY = "RME_SCRIPT_CREATOR_API_KEY"` |
| workspace_core\script_creator.py:77 | endpoint_url | INFO | `https://api.openai.com/v1/chat/completions` |
| workspace_core\script_creator.py:84 | endpoint_url | INFO | `https://api.deepseek.com/chat/completions` |
| workspace_core\script_creator.py:91 | endpoint_url | INFO | `https://api.mistral.ai/v1/chat/completions` |
| workspace_core\script_creator.py:98 | endpoint_url | INFO | `https://api.anthropic.com/v1/messages` |
| workspace_core\script_creator.py:105 | endpoint_url | INFO | `https://generativelanguage.googleapis.com/v1beta/models` |
| workspace_core\script_creator.py:201 | endpoint_url | INFO | `https://github.com/zimbadev/crystalserver).\n` |
| workspace_core\script_creator.py:217 | endpoint_url | INFO | `https://github.com/zimbadev/crystalserver).` |
| workspace_core\script_creator.py:299 | endpoint_url | INFO | `https://api.anthropic.com/v1/messages` |
| workspace_core\script_creator.py:313 | endpoint_url | INFO | `https://generativelanguage.googleapis.com/v1beta/models` |
| workspace_core\updater.py:20 | endpoint_url | INFO | `https://api.github.com/repos/ricker72/RME-Alpha-AI/releases/latest` |
| workspace_ipc.py:15 | ip_address | INFO | `127.0.0.1` |
| workspace_ipc.py:56 | token | ALTO | `token = secrets.token_urlsafe` |
