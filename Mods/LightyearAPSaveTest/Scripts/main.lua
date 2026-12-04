-- Dormant, disposable-world-only save trigger test.
local base='Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\save-test\\'
local request,response=base..'request.tsv',base..'response.tsv'
local function text(value)
 if type(value)=='string' then return value end
 local ok,result=pcall(function()return value:ToString()end);if ok then return result end
end
local function reply(nonce,world,status)
 local f=io.open(response..'.tmp','w');if not f then return end
 f:write(nonce,'\t',world,'\t',status,'\n');f:close();os.remove(response);os.rename(response..'.tmp',response)
end
local function poll()
 local f=io.open(request,'r');if not f then return end;local line=f:read('*l');f:close();if not line then return end
 local nonce,world=line:match('^([a-f0-9]+)\t([^\t\r\n]+)$');if not nonce or #nonce~=32 then return end
 local state=FindFirstOf('FarMechGameStateBase');if not state or not state:IsValid() then return end
 local ok,current=pcall(function()return text(state.WorldId)end);if not ok or not current then return end
 if current~=world then if os.remove(request)then reply(nonce,world,'world_mismatch')end;return end
 -- FindAllOf excludes class defaults. Never guess if several live save
 -- components exist: the test only runs when there is exactly one.
 local components=FindAllOf('SaveLoadComponentBase') or {};local valid={}
 for _,component in ipairs(components)do if component:IsValid()then valid[#valid+1]=component end end
 if #valid~=1 then if os.remove(request)then reply(nonce,world,'component_count_'..tostring(#valid))end;return end
 local component=valid[1]
 if not os.remove(request)then return end
 local called,result=pcall(function()return component:TriggerSaveGame(true,false)end)
 local status=not called and 'call_failed' or result==true and 'accepted' or result==false and 'rejected' or 'unknown_return'
 reply(nonce,world,status)
end
print('[SaveTest] dormant; waiting for world-bound request\n')
LoopInGameThreadWithDelay(500,poll)
