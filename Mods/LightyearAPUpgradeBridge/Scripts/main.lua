-- Uninstalled experiment. Chip/module hooks and grants have NOT been tested in game.
local base="Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\upgrade-bridge\\"
local config,request,response=base.."gate.tsv",base.."grant.request",base.."grant.response"
local f=io.open(config,"r");if not f then print("[UpgradeBridge] No configuration; inactive\n");return end
local kinds={chip={method="Server_UnlockChip",gated={}},module={method="Server_UnlockMechModule",gated={}}}
local valid,bound_world=true,nil
for line in f:lines() do
    local kind,name=line:match("^([%w_]+)\t([^\t\r\n]+)$")
    if kind=="world" and not bound_world then bound_world=name
    elseif not name or not name:match("^[%w_]+$") then valid=false;break
    elseif kind=="chip_sink" and not kinds.chip.sink then kinds.chip.sink=name
    elseif kind=="module_sink" and not kinds.module.sink then kinds.module.sink=name
    elseif kinds[kind] and not kinds[kind].gated[name:lower()] then kinds[kind].gated[name:lower()]=true
    else valid=false;break end
end
f:close()
for _,k in pairs(kinds) do
    local count=0;for _ in pairs(k.gated) do count=count+1 end
    if count>0 then
        if not k.sink or k.gated[k.sink:lower()] then valid=false end
        k.enabled=true
    elseif k.sink then valid=false end
end
if not valid or not bound_world or (not kinds.chip.enabled and not kinds.module.enabled) then print("[UpgradeBridge] Invalid config; inactive\n");return end
local function install(kind)
    local k=kinds[kind];if not k.enabled or k.ready then return end
    local ok,pre,post=pcall(RegisterHook,"/Script/FarMech.FarMechGameStateBase:"..k.method,function(context,param)
        local success,err=pcall(function()
            local state=context:get();if not state or not state:IsValid() then return end
            local world=state.WorldId;if type(world)~="string" then world=world:ToString() end
            if world~=bound_world then return end
            local name=param:get():ToString()
            if k.gated[name:lower()] and not k.granting then param:set(FName(k.sink)) end
        end)
        if not success then print("[UpgradeBridge] Gate error: "..tostring(err).."\n") end
    end,function()end)
    if ok and pre~=nil and post~=nil then k.ready=true end
end
local function reply(nonce,world,index,status)
    local tmp=response..".tmp";local out=io.open(tmp,"w");if not out then return end
    out:write(nonce,"\t",world,"\t",index,"\t",status,"\n");out:close()
    os.remove(response);os.rename(tmp,response)
end
local function poll()
    for kind in pairs(kinds) do install(kind) end
    local input=io.open(request,"r");if not input then return end
    local line=input:read("*l");input:close();if not line then return end
    local nonce,world,index,kind,name=line:match("^([a-f0-9]+)\t([^\t\r\n]+)\t(%d+)\t([a-z]+)\t([%w_]+)$")
    local k=kinds[kind]
    if not nonce or #nonce~=32 or not k or not k.enabled or not k.gated[name:lower()] then print("[UpgradeBridge] Invalid request\n");return end
    if not k.ready then return end
    local state=FindFirstOf("FarMechGameStateBase");if not state or not state:IsValid() then return end
    local ok,current=pcall(function()local id=state.WorldId;if type(id)~="string" then id=id:ToString() end;return id end)
    if not ok or type(current)~="string" or current=="" then return end
    if current~=world or world~=bound_world then if os.remove(request) then reply(nonce,world,index,"world_mismatch") end;return end
    if not os.remove(request) then return end
    k.granting=true
    local success,err=pcall(function()state[k.method](state,FName(name))end)
    k.granting=false
    reply(nonce,world,index,success and "invoked" or "call_failed")
    if not success then print("[UpgradeBridge] Grant failed: "..tostring(err).."\n") end
end
for kind in pairs(kinds) do install(kind) end
LoopInGameThreadWithDelay(500,poll)
