-- utils/xml_parser.lua
-- Minimal XML parser for simple project XML files (items.xml, materials.xml, tilesets.xml)
-- This parser extracts elements and their attributes into a Lua table.
-- It does NOT handle namespaces, CDATA, comments, or complex nested structures beyond one level.

local xml_parser = {}

-- Helper to trim whitespace
local function trim(s)
  return s:match('^%s*(.-)%s*$')
end

-- Parse a single XML tag line like <item id="123" name="Sword"/>
local function parse_tag(line)
  local tag = {}
  line = trim(line)
  -- Remove leading '<' and trailing '>' or '/>'
  line = line:gsub('^<', ''):gsub('>%s*$', '')
  -- Self-closing slash handling
  line = line:gsub('/$', '')
  local name, rest = line:match('^(%S+)%s*(.*)')
  tag.name = name
  tag.attr = {}
  if rest then
    for k, v in rest:gmatch('(%w+)%s*=%s*"([^"]-)"') do
      tag.attr[k] = v
    end
  end
  return tag
end

-- Very simple recursive parser that builds a list of top‑level elements.
function xml_parser.parse_file(path)
  local file = assert(io.open(path, "r"), "Cannot open XML file: " .. path)
  local result = {}
  for line in file:lines() do
    line = trim(line)
    if line:sub(1,1) == "<" and not line:find("^<%?xml") then
      -- Skip closing tags
      if line:sub(2,2) ~= '/' then
        local tag = parse_tag(line)
        table.insert(result, tag)
      end
    end
  end
  file:close()
  return result
end

return xml_parser
