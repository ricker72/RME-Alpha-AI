-- utils/http_request.lua
-- Simple HTTP POST helper using LuaSocket and ltn12
-- Requires LuaSocket (socket.http) and a JSON library (dkjson) available in the runtime.

local http = require("socket.http")
local ltn12 = require("ltn12")
local json = require("utils.dkjson")

local _M = {}

--- Perform a POST request with JSON body.
-- @param url string HTTP endpoint URL.
-- @param body table Lua table to be JSON-encoded as request payload.
-- @param api_key string Optional Bearer token for Authorization header.
-- @return table Decoded JSON response, or nil+error message.
function _M.post_json(url, body, api_key)
  assert(type(url) == "string", "url must be a string")
  assert(type(body) == "table", "body must be a table")

  local request_body = json.encode(body)
  local response_chunks = {}

  local headers = {
    ["Content-Type"] = "application/json",
    ["Content-Length"] = tostring(#request_body)
  }
  if api_key then
    headers["Authorization"] = "Bearer " .. api_key
  end

  local ok, code, response_headers, status = http.request {
    url = url,
    method = "POST",
    headers = headers,
    source = ltn12.source.string(request_body),
    sink = ltn12.sink.table(response_chunks)
  }

  if not ok then
    return nil, "HTTP request failed: " .. tostring(code)
  end

  local response_body = table.concat(response_chunks)
  -- Attempt to decode JSON response
  local decoded, pos, err = json.decode(response_body, 1, nil)
  if err then
    return nil, "JSON decode error at position " .. pos .. ": " .. err
  end
  return decoded, nil
end

return _M
