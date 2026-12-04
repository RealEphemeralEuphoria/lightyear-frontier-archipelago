-- Staged read-only candidate observer. Not installed or validated in game.
-- OnCompletion is reflected as a no-argument QuestObjectiveComponent event.
local output="Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\quest-completions.tsv"
local path="/Script/FarMech.QuestObjectiveComponent:OnCompletion"
local ready=false
local function text(value)
    if type(value)=="string" then return value end
    local ok,result=pcall(function() return value:ToString() end)
    if ok and type(result)=="string" then return result end
    return nil
end
local function safe(value)
    return type(value)=="string" and value~="" and value~="None" and not value:find("[\t\r\n]")
end
local function observe(context)
    local ok,world,quest,objective=pcall(function()
        local state=FindFirstOf("FarMechGameStateBase")
        if not state or not state:IsValid() then return nil end
        local obj=context:get()
        return text(state.WorldId),text(obj.ParentQuest.EngineName),text(obj.ObjectiveId)
    end)
    if not ok or not safe(world) or not safe(quest) or not safe(objective) then return end
    local f=io.open(output,"a");if not f then return end
    f:write(world,"\t",quest,"\t",objective,"\n");f:close()
end
local function install()
    if ready then return end
    local ok,pre,post=pcall(RegisterHook,path,function() end,observe)
    if ok and pre~=nil and post~=nil then ready=true;print("[QuestObserver] Candidate completion hook registered\n") end
end
install();LoopInGameThreadWithDelay(5000,install)
