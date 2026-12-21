local path = 'Mods/LightyearAPConstructBridge/Scripts/main.lua'
local base = 'Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\construct-bridge\\'
local files = {}
local oldopen = io.open
io.open = function(name, mode)
    if not name:find('construct%-bridge') then return oldopen(name, mode) end
    if mode == 'r' then
        local value = files[name]
        if not value then return nil end
        local done = false
        return {lines = function()
            local index = 0
            return function()
                if done then return nil end
                index = index + 1
                local line = value[index]
                if not line then done = true end
                return line
            end
        end, read = function() return value[1] end, close = function() end}
    end
    if mode == 'w' then
        local buf = {}
        return {write = function(_, ...)
            for _, x in ipairs({...}) do buf[#buf + 1] = tostring(x) end
        end, close = function() files[name] = buf end}
    end
    error('unexpected mode')
end
os.remove = function(name) if files[name] then files[name] = nil; return true end end
os.rename = function(a, b) if files[a] then files[b] = files[a]; files[a] = nil; return true end end
FName = function(s) return s end
local state = {WorldId = 'world-1', IsValid = function() return true end, unlocked = nil}
state.Server_UnlockConstruct = function(_, name) state.unlocked = name end
FindFirstOf = function(name)
    if name == 'FarMechGameStateBase' then return state end
end
local hook_fn = nil
RegisterHook = function(name, pre, post)
    assert(name == '/Script/FarMech.FarMechGameStateBase:Server_UnlockConstruct')
    hook_fn = pre
    return 1, 2
end
local poll = nil
LoopInGameThreadWithDelay = function(_, fn) poll = fn end
assert(loadfile(path))()
assert(poll, 'poll callback missing')
assert(hook_fn, 'hook missing')
-- Missing config at startup must stay inactive.
poll()
assert(state.unlocked == nil)
-- Install valid config while the game is running; poll reloads it.
files[base .. 'gate.tsv'] = {'world\tworld-1', 'sink\tHomeBase', 'unlock\tOilPresser'}
poll()
local redirected = nil
local context = {get = function() return state end}
local param = {get = function() return {ToString = function() return 'OilPresser' end} end,
               set = function(_, value) redirected = value end}
hook_fn(context, param)
assert(redirected == 'HomeBase', 'reloaded gate did not redirect unlock')
-- A different world in the config deactivates the old binding.
files[base .. 'gate.tsv'] = {'world\tworld-2', 'sink\tHomeBase', 'unlock\tOilPresser'}
poll()
redirected = nil
hook_fn(context, param)
assert(redirected == nil, 'gate stayed active after world change')
-- Removing the optional gate must clear the previous binding.
files[base .. 'gate.tsv'] = {'world\tworld-1', 'sink\tHomeBase', 'unlock\tOilPresser'}
poll()
files[base .. 'gate.tsv'] = nil
poll()
redirected = nil
hook_fn(context, param)
assert(redirected == nil, 'gate stayed active after config removal')
print('PASS: construct gate reloads without restart and tolerates missing config')
