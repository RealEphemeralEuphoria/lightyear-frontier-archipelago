-- Starts the hidden Lightyear Frontier Archipelago sidecar once per game launch.
local command = "__LAUNCH_COMMAND__"
local launched = false
local function start_sidecar()
    if launched then return end
    launched = true
    local ok, result = pcall(os.execute, command)
    if not ok or result == false then
        print("[LightyearAPLauncher] sidecar launch failed: " .. tostring(result) .. "\n")
    else
        print("[LightyearAPLauncher] sidecar launch requested\n")
    end
end
LoopInGameThreadWithDelay(1500, start_sidecar)
