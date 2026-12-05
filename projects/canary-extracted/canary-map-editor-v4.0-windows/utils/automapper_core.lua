-- utils/automapper_core.lua
-- Núcleo del AI Automapper.
-- Usa rutas RELATIVAS al script (relativas a utils/).

local json       = dofile("../utils/dkjson.lua")
local xml_parser = dofile("../utils/xml_parser.lua")
local cfg        = dofile("../config/claude_key.lua")

-- ============================================================
-- LuaSocket (opcional — el editor puede no tenerlo)
-- ============================================================
local ok_socket, socket_http = pcall(require, "socket.http")
local ok_ltn12,  ltn12       = pcall(require, "ltn12")
local ok_lfs,    lfs         = pcall(require, "lfs")

-- ============================================================
-- HTTP POST JSON hacia la API de Claude
-- ============================================================
local function http_post_json(url, body_table, api_key)
  if not ok_socket then
    error("LuaSocket no disponible: instala socket.http para continuar.")
  end
  if not ok_ltn12 then
    error("ltn12 no disponible: instala LuaSocket completo.")
  end

  local request_body   = json.encode(body_table)
  local response_chunks = {}

  local headers = {
    ["Content-Type"]         = "application/json",
    ["Content-Length"]       = tostring(#request_body),
    ["x-api-key"]            = api_key,
    ["anthropic-version"]    = "2023-06-01",
  }

  local ok, code = socket_http.request {
    url    = url,
    method = "POST",
    headers = headers,
    source  = ltn12.source.string(request_body),
    sink    = ltn12.sink.table(response_chunks),
  }

  if not ok then
    return nil, "HTTP fallida: " .. tostring(code)
  end

  local body = table.concat(response_chunks)
  local decoded, _, err = json.decode(body)
  if err then
    return nil, "JSON error: " .. tostring(err) .. " | Raw: " .. body:sub(1, 200)
  end
  return decoded, nil
end

-- ============================================================
-- Carga de assets XML del proyecto
-- ============================================================
local function load_assets()
  return {
    items     = xml_parser.parse_file("../items.xml"),
    materials = xml_parser.parse_file("../materials.xml"),
    tilesets  = xml_parser.parse_file("../tilesets.xml"),
  }
end

-- ============================================================
-- Construcción del prompt para Claude
-- ============================================================
local function build_prompt(level, description)
  return string.format(
    "\n\nHuman: Diseña una zona de mapa de Tibia para nivel %d.\n"
    .. "Incluye estas características: %s.\n"
    .. "Usa SOLO IDs de tiles de items.xml, materials.xml y tilesets.xml.\n"
    .. "Devuelve ÚNICAMENTE un objeto JSON con esta estructura:\n"
    .. '{"placements":[{"x":0,"y":0,"z":7,"tileId":100}]}\n'
    .. "Sin texto adicional, solo el JSON.\n\nAssistant:",
    level, description
  )
end

-- ============================================================
-- Escritura del mapa en disco
-- ============================================================
local function write_output(level, map_data)
  -- Intentar escribir en ../output/ (relativo a utils/)
  local out_dir = "../output"
  if ok_lfs and not lfs.attributes(out_dir, "mode") then
    lfs.mkdir(out_dir)
  end

  local path = string.format("%s/zone_level_%d.json", out_dir, level)
  local f, err_msg = io.open(path, "w")
  if not f then
    -- Fallback: escribe junto al script
    path = string.format("zone_level_%d.json", level)
    f = assert(io.open(path, "w"), "No se pudo abrir archivo de salida")
  end

  f:write(json.encode(map_data))
  f:close()
  print("[AI Automapper] Mapa guardado en: " .. path)
  return path
end

-- ============================================================
-- API pública
-- ============================================================
local M = {}

function M.generate_zone(level, description)
  level       = tonumber(level) or 300
  description = description or "temple, island in the sea, mountains, ladders, ramps, traps, nature, brush"

  print(string.format("[AI Automapper] Generando zona nivel %d...", level))

  local prompt = build_prompt(level, description)
  local body   = {
    model                = "claude-2",
    max_tokens_to_sample = 2048,
    prompt               = prompt,
    temperature          = 0.7,
    stop_sequences       = {"\n\nHuman:"},
  }

  print("[AI Automapper] Llamando a Claude API...")
  local response, err = http_post_json("https://api.anthropic.com/v1/complete", body, cfg.api_key)
  if err then error("[AI Automapper] Error HTTP: " .. err) end

  local json_str = response and response.completion
  if not json_str or json_str == "" then
    error("[AI Automapper] Respuesta inesperada: " .. json.encode(response or {}))
  end

  print("[AI Automapper] Decodificando respuesta JSON...")
  local map_data, _, decode_err = json.decode(json_str)
  if decode_err then
    error("[AI Automapper] Error JSON: " .. decode_err .. "\n" .. json_str:sub(1, 300))
  end
  if not map_data or not map_data.placements then
    error("[AI Automapper] Sin campo 'placements': " .. json_str:sub(1, 300))
  end

  local path = write_output(level, map_data)
  print(string.format("[AI Automapper] Zona nivel %d generada con %d tiles → %s",
    level, #map_data.placements, path))

  return map_data
end

return M
