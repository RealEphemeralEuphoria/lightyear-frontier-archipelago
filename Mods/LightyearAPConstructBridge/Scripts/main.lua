-- Staged experiment: generalized version of the tested Crusher-only hook.
-- It is not installed, and must not be used for a real multiworld.
local base = "Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\construct-bridge\\"
local config, request, response = base.."gate.tsv", base.."grant.request", base.."grant.response"
local file = io.open(config, "r")
if not file then print("[ConstructBridge] No configuration; inactive\n"); return end
local gated, sink, count, bound_world = {}, nil, 0, nil
for line in file:lines() do
    local kind, name = line:match("^([a-z]+)\t([^\t\r\n]+)$")
    if kind == "world" and not bound_world then bound_world = name
    elseif kind == "sink" and name:match("^[%w_]+$") and not sink then sink = name
    elseif kind == "unlock" and name:match("^[%w_]+$") and not gated[name:lower()] then gated[name:lower()] = true; count = count + 1
    else file:close(); print("[ConstructBridge] Invalid configuration; inactive\n"); return end
end
file:close()
if not bound_world or not sink or count == 0 or gated[sink:lower()] then
    print("[ConstructBridge] Invalid gate or sink; inactive\n"); return
end
local ready, granting = false, false
local function install()
    if ready then return end
    local ok, pre, post = pcall(RegisterHook, "/Script/FarMech.FarMechGameStateBase:Server_UnlockConstruct", function(context, param)
        local success, err = pcall(function()
            local state=context:get()
            if not state or not state:IsValid() then return end
            local world=state.WorldId
            if type(world)~="string" then world=world:ToString() end
            if world~=bound_world then return end
            local name = param:get():ToString()
            if gated[name:lower()] and not granting then param:set(FName(sink)) end
        end)
        if not success then print("[ConstructBridge] Gate error: "..tostring(err).."\n") end
    end, function() end)
    if ok and pre ~= nil and post ~= nil then ready = true end
end
local function reply(nonce, world, index, status)
    local temporary = response..".tmp"
    local f = io.open(temporary, "w"); if not f then return end
    f:write(nonce, "\t", world, "\t", index, "\t", status, "\n"); f:close()
    os.remove(response); os.rename(temporary, response)
end
local function poll()
    install(); if not ready then return end
    local f = io.open(request, "r"); if not f then return end
    local line = f:read("*l"); f:close()
    if not line then return end
    local nonce, world, index, unlock = line:match("^([a-f0-9]+)\t([^\t\r\n]+)\t(%d+)\t([%w_]+)$")
    if not nonce or #nonce ~= 32 or not gated[unlock:lower()] then
        print("[ConstructBridge] Invalid request; left for inspection\n"); return
    end
    local state = FindFirstOf("FarMechGameStateBase")
    if not state or not state:IsValid() then return end
    local ok, current = pcall(function()
        local id = state.WorldId
        if type(id) ~= "string" then id = id:ToString() end
        return id
    end)
    if not ok or type(current) ~= "string" or current == "" then return end
    if current ~= world or world ~= bound_world then
        if os.remove(request) then reply(nonce, world, index, "world_mismatch") end
        return
    end
    if not os.remove(request) then return end
    granting = true
    local called, err = pcall(function() state:Server_UnlockConstruct(FName(unlock)) end)
    granting = false
    reply(nonce, world, index, called and "invoked" or "call_failed")
    if not called then print("[ConstructBridge] Grant failed: "..tostring(err).."\n") end
end
install()
LoopInGameThreadWithDelay(500, poll)
print("[ConstructBridge] Experimental gate loaded\n")
