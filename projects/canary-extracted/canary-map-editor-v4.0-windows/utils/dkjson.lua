-- utils/dkjson.lua
-- Minimal JSON encode/decode (subset of dkjson) sufficient for AI Automapper.
-- Supports encoding of Lua tables (arrays and objects) and decoding of simple JSON objects/arrays.

local json = {}

local esc_map = {
  ['"'] = '\\"',
  ['\\'] = '\\\\',
  ['\b'] = '\\b',
  ['\f'] = '\\f',
  ['\n'] = '\\n',
  ['\r'] = '\\r',
  ['\t'] = '\\t',
}

local function encode_value(v)
  local t = type(v)
  if t == "nil" then
    return "null"
  elseif t == "boolean" then
    return v and "true" or "false"
  elseif t == "number" then
    return tostring(v)
  elseif t == "string" then
    return '"' .. v:gsub('["\\%c]', function(c) return esc_map[c] or string.format('\\u%04X', c:byte()) end) .. '"'
  elseif t == "table" then
    return json.encode(v)
  else
    error("unsupported type: " .. t)
  end
end

function json.encode(tbl)
  local is_array = true
  local max = 0
  for k, _ in pairs(tbl) do
    if type(k) ~= "number" then
      is_array = false
      break
    else
      if k > max then max = k end
    end
  end
  local parts = {}
  if is_array then
    for i = 1, max do
      table.insert(parts, encode_value(tbl[i]))
    end
    return "[" .. table.concat(parts, ",") .. "]"
  else
    for k, v in pairs(tbl) do
      table.insert(parts, encode_value(k) .. ":" .. encode_value(v))
    end
    return "{" .. table.concat(parts, ",") .. "}"
  end
end

local function decode_error(msg, pos)
  error("JSON decode error at position " .. pos .. ": " .. msg)
end

function json.decode(str, pos)
  pos = pos or 1
  local function skip_ws()
    while true do
      local c = str:sub(pos, pos)
      if c == ' ' or c == '\n' or c == '\r' or c == '\t' then
        pos = pos + 1
      else break end
    end
  end
  local function parse_value()
    skip_ws()
    local c = str:sub(pos, pos)
    if c == '{' then
      return parse_object()
    elseif c == '[' then
      return parse_array()
    elseif c == '"' then
      return parse_string()
    elseif c:match('[%d%-]') then
      return parse_number()
    elseif str:sub(pos, pos+3) == 'true' then
      pos = pos + 4
      return true
    elseif str:sub(pos, pos+4) == 'false' then
      pos = pos + 5
      return false
    elseif str:sub(pos, pos+3) == 'null' then
      pos = pos + 4
      return nil
    else
      decode_error('unexpected character "' .. c .. '"', pos)
    end
  end
  function parse_string()
    pos = pos + 1 -- skip opening quote
    local start = pos
    local result = ''
    while true do
      local c = str:sub(pos, pos)
      if c == '"' then
        result = result .. str:sub(start, pos-1)
        pos = pos + 1
        return result
      elseif c == '\\' then
        result = result .. str:sub(start, pos-1)
        local esc = str:sub(pos+1, pos+1)
        if esc == '"' or esc == '\\' or esc == '/' then result = result .. esc
        elseif esc == 'b' then result = result .. '\b'
        elseif esc == 'f' then result = result .. '\f'
        elseif esc == 'n' then result = result .. '\n'
        elseif esc == 'r' then result = result .. '\r'
        elseif esc == 't' then result = result .. '\t'
        else decode_error('invalid escape "' .. esc .. '"', pos) end
        pos = pos + 2
        start = pos
      else
        pos = pos + 1
      end
    end
  end
  function parse_number()
    local start = pos
    while str:sub(pos, pos):match('[0-9+\-eE%.]') do pos = pos + 1 end
    local num_str = str:sub(start, pos-1)
    local num = tonumber(num_str)
    if not num then decode_error('invalid number', start) end
    return num
  end
  function parse_array()
    pos = pos + 1
    local arr = {}
    skip_ws()
    if str:sub(pos, pos) == ']' then pos = pos + 1; return arr end
    while true do
      table.insert(arr, parse_value())
      skip_ws()
      local delim = str:sub(pos, pos)
      if delim == ']' then pos = pos + 1; break end
      if delim ~= ',' then decode_error('expected "," or "]"', pos) end
      pos = pos + 1
    end
    return arr
  end
  function parse_object()
    pos = pos + 1
    local obj = {}
    skip_ws()
    if str:sub(pos, pos) == '}' then pos = pos + 1; return obj end
    while true do
      local key = parse_string()
      skip_ws()
      if str:sub(pos, pos) ~= ':' then decode_error('expected ":" after key', pos) end
      pos = pos + 1
      local value = parse_value()
      obj[key] = value
      skip_ws()
      local delim = str:sub(pos, pos)
      if delim == '}' then pos = pos + 1; break end
      if delim ~= ',' then decode_error('expected "," or "}"', pos) end
      pos = pos + 1
    end
    return obj
  end
  local result = parse_value()
  skip_ws()
  if pos <= #str then decode_error('trailing characters', pos) end
  return result, pos
end

return json
