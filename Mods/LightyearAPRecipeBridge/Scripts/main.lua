-- Experimental generic recipe bridge, staged only; not production safe.
-- Configuration: world<TAB>ID, sink<TAB>ID, unlock<TAB>ID per gated recipe.
local base="Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\recipe-bridge\\"
local config=base.."gate.tsv"
local request,response=base.."grant.request",base.."grant.response"
local function text(v)
 if type(v)=="string" then return v end
 local ok,s=pcall(function()return v:ToString()end)
 if ok and type(s)=="string" then return s end
end
local function read(path)
 local f=io.open(path,"r");if not f then return nil end
 local v=f:read("*l");f:close();return v
end
local file=io.open(config,"r");if not file then print("[RecipeBridge] inactive: no config\n");return end
local world,sink,gated=nil,nil,{}
for line in file:lines() do
 local k,v=line:match("^([a-z]+)\t([^\t\r\n]+)$")
 if k=="world" and not world then world=v
 elseif k=="sink" and not sink and v:match("^[%w_]+$") then sink=v
 elseif k=="unlock" and v:match("^[%w_]+$") and not gated[v:lower()] then gated[v:lower()]=v
 else file:close();print("[RecipeBridge] invalid config\n");return end
end
file:close()
if not world or not sink or not next(gated) or gated[sink:lower()] then print("[RecipeBridge] invalid config\n");return end
local function allowed(name)return read(base.."allow-"..name..".txt")==world end
-- Some recipe unlocks go through this function. Redirecting them before the
-- call avoids the polling window for that path. Milestone/load code can also
-- modify the array directly, so the fallback below is still necessary.
local hook_ready=false
local function install_hook()
 if hook_ready then return end
 local ok,pre,post=pcall(RegisterHook,'/Script/FarMech.FarMechGameStateBase:UnlockCompositeRecipes',function(context,param)
  local success,err=pcall(function()
   local state=context:get()
   if not state or not state:IsValid() or text(state.WorldId)~=world then return end
   local name=gated[(text(param:get()) or ''):lower()]
   if name and not allowed(name) then
    param:set(FName(sink))
    print('[RecipeBridge] redirected direct unlock: '..name..'\n')
   end
  end)
  if not success then print('[RecipeBridge] hook error: '..tostring(err)..'\n') end
 end,function()end)
 if ok and pre~=nil and post~=nil then hook_ready=true end
end
-- A milestone can insert reward recipes without calling the direct unlock
-- function. Temporarily replace only gated rewards during that call, then
-- restore the table by index so another world is not affected by the patch.
local milestone_hook_ready=false
local milestone_frames={}
local function restore_rewards(frame)
 if not frame or not frame.row then return end
 frame.row.RecipeRewards:ForEach(function(index,entry)
  local name=frame.original[index]
  if name then
   if (text(entry:get()) or ''):lower()~=sink:lower() then error('milestone reward changed during call') end
   entry:set(FName(name))
  end
 end)
end
local function install_milestone_hook()
 if milestone_hook_ready then return end
 local ok,pre,post=pcall(RegisterHook,'/Script/FarMech.DeliverySystem:UnlockMilestone',function(context,param)
  local frame={original={}}
  milestone_frames[#milestone_frames+1]=frame
  local success,err=pcall(function()
   local state=FindFirstOf('FarMechGameStateBase')
   if not state or not state:IsValid() or text(state.WorldId)~=world then return end
   local system=context:get();if not system or not system:IsValid() then return end
   local milestone=text(param:get());if not milestone or milestone=='' then return end
   local row=system.DeliveryMilestonesTable:FindRow(milestone);if not row then return end
   frame.row=row
   local changed=0
   row.RecipeRewards:ForEach(function(index,entry)
    local name=gated[(text(entry:get()) or ''):lower()]
    if name and not allowed(name) then
     frame.original[index]=name
     entry:set(FName(sink))
     changed=changed+1
    end
   end)
   if changed>0 then print('[RecipeBridge] withheld '..tostring(changed)..' reward(s) for '..milestone..'\n') end
  end)
  if not success then
   local restored,problem=pcall(restore_rewards,frame)
   frame.row=nil
   print('[RecipeBridge] milestone hook error: '..tostring(err)..'\n')
   if not restored then print('[RecipeBridge] milestone restore error: '..tostring(problem)..'\n') end
  end
 end,function()
  local frame=table.remove(milestone_frames)
  local success,err=pcall(restore_rewards,frame)
  if not success then print('[RecipeBridge] milestone restore error: '..tostring(err)..'\n') end
 end)
 if ok and pre~=nil and post~=nil then milestone_hook_ready=true end
end
local function reply(nonce,index,status)
 local f=io.open(response..".tmp","w");if not f then return end
 f:write(nonce,"\t",world,"\t",index,"\t",status,"\n");f:close();os.remove(response);os.rename(response..".tmp",response)
end
local reported=false
local function poll()
 install_hook()
 install_milestone_hook()
 local state=FindFirstOf("FarMechGameStateBase");if not state or not state:IsValid() then return end
 local ok,current=pcall(function()return text(state.WorldId)end);if not ok or current~=world then return end
 local line=read(request)
 if line then
  local nonce,w,index,name=line:match("^([a-f0-9]+)\t([^\t\r\n]+)\t(%d+)\t([%w_]+)$")
  local canonical=name and gated[name:lower()]
  if nonce and #nonce==32 and w==world and canonical and os.remove(request) then
   local path=base.."allow-"..canonical..".txt";local f=io.open(path..".tmp","w")
   if not f then reply(nonce,index,"write_failed");return end
   f:write(world,"\n");f:close();os.remove(path)
   if not os.rename(path..".tmp",path) then reply(nonce,index,"write_failed");return end
   local called,result=pcall(function()return state:UnlockCompositeRecipes(FName(canonical))end)
   if not called then os.remove(path);reply(nonce,index,"call_failed");return end
   if result==false then
    -- A repeated unlock can return false even when the live state already
    -- contains the recipe. Keep the marker in that case so it can be saved;
    -- otherwise fail instead of waiting forever for an impossible receipt.
    local has_recipe=false
    local checked=pcall(function()state.AcquiredRecipes:ForEach(function(_,entry)
     if (text(entry:get()) or ''):lower()==canonical:lower() then has_recipe=true end
    end)end)
    if not checked or not has_recipe then os.remove(path);reply(nonce,index,'unlock_rejected');return end
   end
   reply(nonce,index,"invoked")
  end
 end
 local success,problem=pcall(function()
  local recipes=state.AcquiredRecipes;local have_sink=false
  recipes:ForEach(function(_,e)if (text(e:get()) or ""):lower()==sink:lower() then have_sink=true end end)
  if not have_sink then error("sink missing") end
  recipes:ForEach(function(_,e)
   local name=gated[(text(e:get()) or ""):lower()]
   if name and not allowed(name) then
    e:set(FName(sink))
    print('[RecipeBridge] fallback withheld recipe: '..name..'\n')
   end
  end)
 end)
 if not success and not reported then print("[RecipeBridge] "..tostring(problem).."\n");reported=true end
end
install_hook()
install_milestone_hook()
LoopInGameThreadWithDelay(500,poll)
print("[RecipeBridge] experimental bridge loaded\n")
