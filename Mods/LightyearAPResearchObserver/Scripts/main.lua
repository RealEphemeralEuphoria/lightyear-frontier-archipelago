-- Staged read-only observer. Records world, research pool, and awarded chip.
local output="Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\research-events.tsv"
local path="/Script/FarMech.DeliverySystem:Multicast_OnResearchDeliveryCompleted"
local ready=false
local function text(v)
 if type(v)=="string" then return v end
 local ok,s=pcall(function()return v:ToString()end)
 if ok and type(s)=="string" then return s end
end
local function safe(v)return type(v)=="string" and v~="" and v~="None" and not v:find("[\t\r\n]") end
local function observe(_,pool,chip)
 local ok,world,p,c=pcall(function()
  local s=FindFirstOf("FarMechGameStateBase");if not s or not s:IsValid() then return nil end
  return text(s.WorldId),text(pool:get()),text(chip:get())
 end)
 if not ok or not safe(world) or not safe(p) or not safe(c) then return end
 local f=io.open(output,"a");if f then f:write(world,"\t",p,"\t",c,"\n");f:close() end
end
local function install()
 if ready then return end
 local ok,pre,post=pcall(RegisterHook,path,function()end,observe)
 if ok and pre~=nil and post~=nil then ready=true;print("[ResearchObserver] registered\n")end
end
install();LoopInGameThreadWithDelay(5000,install)
