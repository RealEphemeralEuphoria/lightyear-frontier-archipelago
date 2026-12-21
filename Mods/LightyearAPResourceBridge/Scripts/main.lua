-- Resource grants use per-unit receipts saved with the player's tooltip state.
local base='Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\resource-bridge\\'
local function text(v)
 if type(v)=='string' then return v end
 local ok,s=pcall(function()return v:ToString()end)
 if ok then return s end
end
local function read(path)
 local f=io.open(path,'r');if not f then return nil end
 local v=f:read('*l');f:close();return v
end
local amounts={Wood=10,Stone=10,CopperOre=5,TinOre=5,Clay=5,PlantFiber=10,Wheat=5,PlantOil=5,CopperWire=3}
local function reply(nonce,world,index,status)
 local f=io.open(base..'grant.response.tmp','w');if not f then return end
 f:write(nonce,'\t',world,'\t',index,'\t',status,'\n');f:close()
 os.remove(base..'grant.response');os.rename(base..'grant.response.tmp',base..'grant.response')
end
local function poll()
 local config=read(base..'gate.tsv')
 local bound=config and config:match('^world\t([^\t\r\n]+)$')
 if not bound then return end
 local line=read(base..'grant.request');if not line then return end
 local nonce,world,index,tag,item,quantity=line:match('^([a-f0-9]+)\t([^\t\r\n]+)\t(%d+)\t([a-f0-9]+)\t([%w_]+)\t(%d+)$')
 local total=tonumber(quantity)
 if not nonce or #nonce~=32 or not tag or #tag~=12 or world~=bound or amounts[item]~=total then return end
 local state=FindFirstOf('FarMechGameStateBase');local pc=FindFirstOf('FarMechPlayerController')
 if not state or not state:IsValid() or not pc or not pc:IsValid() or text(state.WorldId)~=bound then return end
 local grant_started=false
 local ok,err=pcall(function()
  local mech=pc.MechCharacter;local tips=FindFirstOf('TooltipManagerComponent')
  if not mech or not mech:IsValid() or not tips or not tips:IsValid() then return end
  local inv=mech.Inventory;if not inv or not inv:IsValid() then return end
  local function read_receipts()
   local seen={}
   local values=tips:GetSaveData()
   local function add(entry)
    local ok,value=pcall(function()return entry:get()end)
    value=text(ok and value or entry)
    if value then seen[value:lower()]=true end
   end
   local function visit(value,depth)
    if depth>3 then error('Unsupported tooltip receipt array') end
    local has_foreach,foreach=pcall(function()return value.ForEach end)
    if has_foreach and type(foreach)=='function' then
     value:ForEach(function(_,entry)add(entry)end)
    elseif type(value)=='table' then
     for _,entry in pairs(value) do visit(entry,depth+1) end
    else add(value) end
   end
   visit(values,0)
   return seen
  end
  local seen=read_receipts()
  for unit=1,total do
   local marker='APResource_'..tag..'_'..index..'_'..unit..'_'..total
   if not seen[marker:lower()] then
    local before=inv:GetNumItemsWithName(FName(item))
    grant_started=true
    inv:Server_AddItem(FName(item),1,1,0)
    local after=inv:GetNumItemsWithName(FName(item))
    if after==before then
     grant_started=false
     reply(nonce,world,index,'full')
     return
    end
    if after~=before+1 then error('Resource amount did not increase as expected') end
    tips:Server_OnTooltipShown(FName(marker))
    seen=read_receipts()
    if not seen[marker:lower()] then error('Resource receipt not visible') end
    grant_started=false
   end
  end
  if os.remove(base..'grant.request') then reply(nonce,world,index,'invoked') end
 end)
 if not ok then
  print('[ResourceBridge] '..tostring(err)..'\n')
  if grant_started and os.rename(base..'grant.request',base..'grant.blocked') then
   reply(nonce,world,index,'ambiguous')
  end
 end
end
LoopInGameThreadWithDelay(500,poll)
