-- Exercise grant replay and failure handling without loading the game.
local path='Mods/LightyearAPResourceBridge/Scripts/main.lua'
local files={}
local base='Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\resource-bridge\\'
files[base..'gate.tsv']='world\tworld-1\n'
local oldopen=io.open
io.open=function(name,mode)
 if not name:find('resource%-bridge') then return oldopen(name,mode) end
 if mode=='r' then
  local value=files[name];if not value then return nil end
  return {read=function()return value:match('([^\n]*)')end,close=function()end}
 end
 if mode=='w' then
  local buf=''
  return {write=function(_,...)for _,x in ipairs({...})do buf=buf..x end end,
          close=function()files[name]=buf end}
 end
 error('unexpected mode')
end
os.remove=function(name)if files[name] then files[name]=nil;return true end end
os.rename=function(a,b)if files[a] then files[b]=files[a];files[a]=nil;return true end end
FName=function(s)return s end
local receipts={};local count=0;local blocked=false
local inv={IsValid=function()return true end,GetNumItemsWithName=function()return count end,
 Server_AddItem=function()if not blocked then count=count+1 end end}
local tips={IsValid=function()return true end,
 GetSaveData=function()return {ForEach=function(_,fn)for i,v in ipairs(receipts)do fn(i,{get=function()return v end})end end}end,
 Server_OnTooltipShown=function(_,name)receipts[#receipts+1]=name end}
local mech={IsValid=function()return true end,Inventory=inv}
local pc={IsValid=function()return true end,MechCharacter=mech}
local state={IsValid=function()return true end,WorldId='world-1'}
FindFirstOf=function(name)return ({FarMechGameStateBase=state,FarMechPlayerController=pc,TooltipManagerComponent=tips})[name]end
LoopInGameThreadWithDelay=function(_,fn)_G.poll=fn end
assert(loadfile(path))()
local nonce=string.rep('a',32);local tag=string.rep('b',12)
local function request(index)files[base..'grant.request']=table.concat({nonce,'world-1',index,tag,'Wood','10'},'\t')..'\n' end
state.WorldId='other-world';request('7');poll();assert(count==0 and files[base..'grant.request'])
state.WorldId='world-1'
request('7');poll();assert(count==10 and #receipts==10);assert(files[base..'grant.response']:match('invoked'))
-- A replay after the game saved its receipts must not grant anything twice.
request('7');poll();assert(count==10 and #receipts==10)
-- Some UE4SS builds convert returned arrays to ordinary Lua tables.
tips.GetSaveData=function()return receipts end
request('9');poll();assert(count==20 and #receipts==20)
request('9');poll();assert(count==20 and #receipts==20)
-- UFunction return values may also be wrapped in a named table.
tips.GetSaveData=function()return {ReturnValue=receipts} end
request('10');poll();assert(count==30 and #receipts==30)
-- A verified zero-change refusal stays pending and retries after space is freed.
blocked=true;request('8');poll();assert(count==30 and files[base..'grant.request']);assert(files[base..'grant.response']:match('full'))
blocked=false;poll();assert(count==40 and not files[base..'grant.request']);assert(files[base..'grant.response']:match('invoked'))
-- An unexpected amount change still stops for inspection instead of retrying blindly.
local old_add=inv.Server_AddItem
inv.Server_AddItem=function()count=count+2 end
request('11');poll();assert(files[base..'grant.blocked']);assert(files[base..'grant.response']:match('ambiguous'))
inv.Server_AddItem=old_add
print('PASS: resource grants, replay, full retry, and ambiguous failure')
