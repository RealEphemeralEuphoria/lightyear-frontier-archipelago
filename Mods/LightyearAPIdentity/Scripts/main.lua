-- Read-only identity handshake experiment. Does not grant items or send checks.
local base="Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\identity\\"
local request=base.."request.tsv"
local response=base.."response.tsv"
local last_nonce=nil
local function poll()
    local f=io.open(request,"r"); if not f then return end
    local nonce=f:read("*l"); f:close()
    if not nonce or not nonce:match("^[a-f0-9]+$") or #nonce~=32 or nonce==last_nonce then return end
    local world="UNAVAILABLE"
    local ok,found=pcall(function()
        local state=FindFirstOf("FarMechGameStateBase")
        if not state or not state:IsValid() then return nil end
        local id=state.WorldId
        if type(id)~="string" then id=id:ToString() end
        if type(id)~="string" or id=="" or id:find("[\t\r\n]") then return nil end
        return id
    end)
    if ok and found then world=found end
    -- Write a complete response before publishing it. Windows rename may not
    -- replace an existing file, so remove the previous response first.
    local temp=base.."response.tmp"
    local out=io.open(temp,"w"); if not out then return end
    out:write(nonce,"\t",world,"\n");out:close()
    os.remove(response)
    if os.rename(temp,response) then last_nonce=nonce end
end
print("[LightyearAPIdentity] read-only identity probe loaded\n")
LoopInGameThreadWithDelay(500,poll)
