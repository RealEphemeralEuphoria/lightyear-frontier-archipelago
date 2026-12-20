-- Native in-game Archipelago connection/chat panel rendered by the Unreal HUD.
-- Reads state from the local sidecar mailbox and writes UI requests as files.
local base = "Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\ui\\"
local state_path = base .. "state.txt"
local request_dir = base .. "requests\\"

local state = {status_state = "", status_text = "Starting Archipelago...", login = false, default_server = "", default_slot = "", messages = {}}
local panel_visible = false
local chat_input = ""
local active_field = "server"
local fields = {server = "", slot = "", password = ""}
local request_counter = 0
local draw_error_reported = false
local login_ui_active = false
local last_default_server = ""
local last_default_slot = ""
local last_status_key = ""
local last_panel = {x = 0, y = 0, w = 0, h = 0}
local status_bar = {x = 20, y = 20, w = 430, h = 30}
local umg_owner, umg_canvas, umg_text, umg_slot = nil, nil, nil, nil
local umg_reported = false
local umg_created_reported = false

local function get_value(param)
    if param == nil then return nil end
    local t = type(param)
    if t == "number" or t == "string" or t == "boolean" then return param end
    local ok, value = pcall(function() return param:get() end)
    if not ok then return nil end
    if type(value) == "number" or type(value) == "string" or type(value) == "boolean" then return value end
    local ok2, text = pcall(function() return value:ToString() end)
    if ok2 and type(text) == "string" then return text end
    return nil
end

local function as_number(param)
    local value = get_value(param)
    if type(value) == "number" then return value end
    return tonumber(value) or 0
end

local function clean(value)
    return (tostring(value or ""):gsub("[\t\r\n]", " "))
end

local function debug_log(message)
    local f = io.open(base .. "hud.log", "a")
    if not f then return end
    pcall(function() f:write(clean(message), "\n") end)
    f:close()
end

local function refresh_state()
    local f = io.open(state_path, "r")
    if not f then return end
    local next_state = {status_state = "", status_text = "", login = false, default_server = "", default_slot = "", messages = {}}
    local ok = pcall(function()
        for line in f:lines() do
            local key, value = line:match("^([^\t]+)\t(.*)$")
            if key == "status_state" then next_state.status_state = value
            elseif key == "status_text" then next_state.status_text = value
            elseif key == "login" then next_state.login = (value == "1")
            elseif key == "default_server" then next_state.default_server = value
            elseif key == "default_slot" then next_state.default_slot = value
            elseif key == "message" then next_state.messages[#next_state.messages + 1] = value
            end
        end
    end)
    f:close()
    if not ok then return end
    state = next_state
    if fields.server == "" and state.default_server ~= "" then fields.server = state.default_server end
    if fields.slot == "" and state.default_slot ~= "" then fields.slot = state.default_slot end
    last_default_server = state.default_server
    last_default_slot = state.default_slot
end

local function set_game_input_blocked(blocked)
    local pc = FindFirstOf("FarMechPlayerController")
    if not pc or not pc:IsValid() then return end
    pcall(function() pc:SetIgnoreMoveInput(blocked) end)
    pcall(function() pc:SetIgnoreLookInput(blocked) end)
    pcall(function() pc.bShowMouseCursor = blocked end)
end

local function get_mouse_position()
    local pc = FindFirstOf("FarMechPlayerController")
    if not pc or not pc:IsValid() then return nil, nil end
    local out = {}
    local ok = pcall(function() return pc:GetMousePosition(out, out) end)
    if not ok then return nil, nil end
    local x, y = out.LocationX, out.LocationY
    if type(x) == "number" and type(y) == "number" then return x, y end
    return nil, nil
end

local function write_request(kind, a, b, c)
    request_counter = request_counter + 1
    local nonce = tostring(os.time()) .. "_" .. tostring(request_counter)
    local temp = request_dir .. "request-" .. nonce .. ".tmp"
    local target = request_dir .. "request-" .. nonce .. ".txt"
    local f = io.open(temp, "w")
    if not f then return false end
    if kind == "connect" then
        f:write("connect\t", clean(a), "\t", clean(b), "\t", clean(c), "\n")
    elseif kind == "say" then
        f:write("say\t", clean(a), "\n")
    end
    f:close()
    if not os.rename(temp, target) then
        os.remove(temp)
        return false
    end
    return true
end

local function set_panel(visible)
    panel_visible = visible
    set_game_input_blocked(visible)
    if visible then
        refresh_state()
        if state.login then active_field = (fields.server == "" and "server") or (fields.slot == "" and "slot") or "server" end
    end
end

local function submit_login()
    if fields.server == "" or fields.slot == "" then
        state.status_text = "Server and slot are required."
        return
    end
    if write_request("connect", fields.server, fields.slot, fields.password) then
        state.status_text = "Connecting..."
        fields.password = ""
        active_field = "server"
    else
        state.status_text = "Sidecar mailbox is not ready."
    end
end

local function submit_chat()
    if chat_input == "" then return end
    if write_request("say", chat_input) then chat_input = "" end
end

local function append_text(text)
    if not panel_visible then return end
    if state.login then
        if active_field == "server" or active_field == "slot" then
            if #fields[active_field] < 120 then fields[active_field] = fields[active_field] .. text end
        elseif active_field == "password" then
            if #fields.password < 120 then fields.password = fields.password .. text end
        end
    else
        if #chat_input < 240 then chat_input = chat_input .. text end
    end
end

local function backspace()
    if not panel_visible then return end
    local function trim(value)
        if #value == 0 then return value end
        return value:sub(1, -2)
    end
    if state.login then
        fields[active_field] = trim(fields[active_field])
    else
        chat_input = trim(chat_input)
    end
end

local function cycle_field()
    if not state.login then return end
    if active_field == "server" then active_field = "slot"
    elseif active_field == "slot" then active_field = "password"
    else active_field = "server" end
end

local function on_return()
    if not panel_visible then return end
    if state.login then
        if fields.server ~= "" and fields.slot ~= "" and (active_field == "password" or active_field == "slot") then
            submit_login()
        else
            cycle_field()
        end
    else
        submit_chat()
    end
end

local function on_escape()
    if panel_visible then
        set_panel(false)
    end
end

local function bind_char(key, plain, shifted)
    RegisterKeyBind(key, function() append_text(plain) end)
    if shifted then
        RegisterKeyBind(key, {ModifierKey.SHIFT}, function() append_text(shifted) end)
    end
end

local function set_umg_text(value)
    if not umg_text or not umg_text:IsValid() then return end
    pcall(function() umg_text:SetText(FText(value)) end)
end

local function get_viewport_size()
    local pc = FindFirstOf("FarMechPlayerController")
    if pc and pc:IsValid() then
        local lib = StaticFindObject("/Script/UMG.Default__WidgetLayoutLibrary")
        if lib and lib:IsValid() then
            local ok, size = pcall(function() return lib:GetViewportSize(pc) end)
            if ok and type(size) == "table" then
                local w = size.X or size.x
                local h = size.Y or size.y
                if type(w) == "number" and type(h) == "number" and w > 0 and h > 0 then return w, h end
            end
        end
        local out = {}
        local ok = pcall(function() return pc:GetViewportSize(out, out) end)
        if ok and type(out.SizeX) == "number" and type(out.SizeY) == "number" and out.SizeX > 0 then
            return out.SizeX, out.SizeY
        end
    end
    return 2000, 1126
end

local function position_umg()
    if not umg_slot or not umg_slot:IsValid() then return end
    local width, height = 460, 340
    local vw, vh = get_viewport_size()
    local anchored = pcall(function()
        umg_slot:SetAnchors({Minimum = {X = 1, Y = 0}, Maximum = {X = 1, Y = 0}})
        umg_slot:SetAlignment({X = 1, Y = 0})
        umg_slot:SetPosition({X = -32, Y = 188})
        umg_slot:SetSize({X = width, Y = height})
        umg_slot:SetAutoSize(false)
        umg_slot:SetZOrder(1000)
    end)
    local x = math.max(24, vw - width - 32)
    local y = 188
    if not anchored then
        if y + height > vh - 28 then y = math.max(24, vh - height - 28) end
        pcall(function()
            umg_slot:SetPosition({X = x, Y = y})
            umg_slot:SetSize({X = width, Y = height})
            umg_slot:SetAutoSize(false)
            umg_slot:SetZOrder(1000)
        end)
    end
    last_panel.x, last_panel.y, last_panel.w, last_panel.h = x, y, width, height
end

local function ensure_umg()
    if umg_text and umg_text:IsValid() then return umg_text end
    local widget = FindFirstOf("Widget_HUD_C")
    if not widget or not widget:IsValid() then
        if not umg_reported then umg_reported = true; debug_log("Widget_HUD_C instance not found") end
        return nil
    end
    umg_owner = widget
    local canvas = nil
    for _, candidate in ipairs({widget.Parent_Canvas, widget.SharedMainCanvas, widget.Common_Canvas, widget.Mech_Canvas, widget.SharedUncurvedCanvas, widget.Pilot_Canvas, widget.PilotMainCanvas}) do
        if candidate and candidate:IsValid() then canvas = candidate; break end
    end
    if not canvas then
        if not umg_reported then umg_reported = true; debug_log("Widget_HUD_C has no usable canvas property") end
        return nil
    end
    umg_canvas = canvas
    local text_class = StaticFindObject("/Script/UMG.TextBlock")
    if not text_class or not text_class:IsValid() then
        if not umg_reported then umg_reported = true; debug_log("TextBlock class not found") end
        return nil
    end
    local outer = widget.WidgetTree or widget
    local ok, created = pcall(function()
        return StaticConstructObject(text_class, outer, 0, 0, 0, nil, false, false, nil)
    end)
    if not ok or not created or not created:IsValid() then
        if not umg_reported then umg_reported = true; debug_log("TextBlock creation failed: " .. tostring(created)) end
        return nil
    end
    umg_text = created
    pcall(function() created:SetText(FText("[AP] Starting Archipelago...")) end)
    pcall(function() created:SetShadowColorAndOpacity({R=0, G=0, B=0, A=1}) end)
    pcall(function() created:SetShadowOffset({X=1.5, Y=1.5}) end)
    pcall(function() created:SetAutoWrapText(true) end)
    pcall(function()
        local slot = canvas:AddChildToCanvas(created)
        if slot and slot:IsValid() then
            umg_slot = slot
            position_umg()
        end
    end)
    if not umg_created_reported then
        umg_created_reported = true
        local vw, vh = get_viewport_size()
        debug_log("UMG TextBlock created on " .. tostring(canvas:GetFullName()) .. " viewport=" .. tostring(vw) .. "x" .. tostring(vh))
    end
    return umg_text
end

local function build_display_text()
    if not panel_visible then
        return "[AP] " .. clean(state.status_text) .. "  [F7 / click]"
    end
    local lines = {}
    lines[#lines + 1] = "Lightyear Frontier Archipelago"
    lines[#lines + 1] = clean(state.status_text)
    lines[#lines + 1] = ""
    if state.login then
        local ids = {"server", "slot", "password"}
        for _, id in ipairs(ids) do
            local value = fields[id]
            if id == "password" then value = string.rep("*", #fields.password) end
            local prefix = (active_field == id) and "> " or "  "
            local label = id:sub(1, 1):upper() .. id:sub(2)
            lines[#lines + 1] = prefix .. label .. ": " .. clean(value)
        end
        lines[#lines + 1] = ""
        lines[#lines + 1] = "Click field or use Tab/Enter to connect"
        lines[#lines + 1] = "Esc: hide panel"
    else
        local max_lines = 4
        local start_index = math.max(1, #state.messages - max_lines + 1)
        for index = start_index, #state.messages do
            lines[#lines + 1] = clean(state.messages[index])
        end
        lines[#lines + 1] = ""
        lines[#lines + 1] = "> " .. clean(chat_input) .. "_"
        lines[#lines + 1] = ""
        lines[#lines + 1] = "Click or press Enter to chat   Esc: hide panel"
    end
    return table.concat(lines, "\n")
end

local function on_click()
    local mx, my = get_mouse_position()
    if not mx then return end
    if not panel_visible then
        local r = last_panel
        if r.w > 0 and mx >= r.x and mx <= r.x + r.w and my >= r.y and my <= r.y + 48 then
            set_panel(true)
        end
        return
    end
    local r = last_panel
    if mx < r.x or mx > r.x + r.w or my < r.y or my > r.y + r.h then return end
    set_game_input_blocked(true)
    if state.login then
        local offset = my - (r.y + 72)
        if offset >= 0 and offset < 26 then active_field = "server"
        elseif offset >= 26 and offset < 52 then active_field = "slot"
        elseif offset >= 52 and offset < 78 then active_field = "password"
        end
    end
end

local function bind_keys()
    RegisterKeyBind(Key.LEFT_MOUSE_BUTTON, on_click)
    RegisterKeyBind(Key.F7, function()
        if state.login and not panel_visible then set_panel(true) else set_panel(not panel_visible) end
    end)
    RegisterKeyBind(Key.ESCAPE, on_escape)
    RegisterKeyBind(Key.RETURN, on_return)
    RegisterKeyBind(Key.TAB, cycle_field)
    RegisterKeyBind(Key.BACKSPACE, backspace)
    RegisterKeyBind(Key.SPACE, function() append_text(" ") end)
    local letters = {"A","B","C","D","E","F","G","H","I","J","K","L","M","N","O","P","Q","R","S","T","U","V","W","X","Y","Z"}
    for _, letter in ipairs(letters) do
        bind_char(Key[letter], letter:lower(), letter)
    end
    local digits = {"ZERO","ONE","TWO","THREE","FOUR","FIVE","SIX","SEVEN","EIGHT","NINE"}
    local shifted_digits = {"", "!", "@", "#", "$", "%", "^", "&", "*", "(", ")"}
    for index, name in ipairs(digits) do
        bind_char(Key[name], tostring(index - 1), shifted_digits[index])
    end
    bind_char(Key.OEM_PERIOD, ".", ">")
    bind_char(Key.OEM_COMMA, ",", "<")
    bind_char(Key.OEM_MINUS, "-", "_")
    bind_char(Key.OEM_PLUS, "=", "+")
    bind_char(Key.OEM_ONE, ";", ":")
    bind_char(Key.OEM_TWO, "/", "?")
    bind_char(Key.OEM_THREE, "`", "~")
    bind_char(Key.OEM_FOUR, "[", "{")
    bind_char(Key.OEM_FIVE, "\\", "|")
    bind_char(Key.OEM_SIX, "]", "}")
    bind_char(Key.OEM_SEVEN, "'", "\"")
end

local function panel_geometry(sx, sy)
    local panel_w = math.min(620, math.max(360, sx - 80))
    local panel_h = math.min(420, math.max(260, sy - 160))
    local x = math.max(24, sx - panel_w - 36)
    local y = math.max(24, 48)
    return x, y, panel_w, panel_h
end

local function draw(hud, sx, sy)
    local x, y, panel_w, panel_h = panel_geometry(sx, sy)
    last_panel.x, last_panel.y, last_panel.w, last_panel.h = x, y, panel_w, panel_h
    local line_h = 20
    local bg = {R=0.05, G=0.07, B=0.10, A=0.88}
    local header = {R=0.11, G=0.14, B=0.19, A=0.96}
    local accent = {R=0.17, G=0.42, B=0.70, A=1.0}
    local white = {R=0.90, G=0.94, B=0.98, A=1.0}
    local muted = {R=0.58, G=0.66, B=0.75, A=1.0}
    local good = {R=0.42, G=0.85, B=0.52, A=1.0}
    local warn = {R=0.92, G=0.72, B=0.25, A=1.0}
    local bad = {R=0.95, G=0.43, B=0.43, A=1.0}

    if not panel_visible then
        local status_color = muted
        if state.status_state == "connected" then status_color = good
        elseif state.status_state == "connecting" then status_color = warn
        elseif state.status_state == "error" or state.status_state == "validation_error" then status_color = bad end
        hud:DrawRect(bg, status_bar.x, status_bar.y, status_bar.w, status_bar.h)
        hud:DrawText("[AP] " .. clean(state.status_text) .. "  [F7 / click]", status_color, status_bar.x + 12, status_bar.y + 7, nil, 1.0, false)
        return
    end

    hud:DrawRect(bg, x, y, panel_w, panel_h)
    hud:DrawRect(header, x, y, panel_w, 34)
    hud:DrawRect(accent, x, y, 4, panel_h)
    hud:DrawText("Lightyear Frontier Archipelago", white, x + 16, y + 9, nil, 1.05, false)
    local status_color = muted
    if state.status_state == "connected" then status_color = good
    elseif state.status_state == "connecting" then status_color = warn
    elseif state.status_state == "error" or state.status_state == "validation_error" then status_color = bad end
    hud:DrawText(clean(state.status_text), status_color, x + 16, y + 46, nil, 1.0, false)

    local cursor_y = y + 72
    if state.login then
        local labels = {
            {id = "server", label = "Server", value = fields.server},
            {id = "slot", label = "Slot", value = fields.slot},
            {id = "password", label = "Password", value = string.rep("*", #fields.password)},
        }
        for _, field in ipairs(labels) do
            local prefix = (active_field == field.id) and "> " or "  "
            hud:DrawText(prefix .. field.label .. ": " .. clean(field.value), white, x + 18, cursor_y, nil, 1.0, false)
            cursor_y = cursor_y + 26
        end
        hud:DrawText("Click field or Tab/Enter to connect   Esc: hide panel", muted, x + 18, cursor_y + 4, nil, 0.95, false)
        cursor_y = cursor_y + 34
    else
        local max_lines = math.floor((panel_h - 132) / line_h)
        local start_index = math.max(1, #state.messages - max_lines + 1)
        for index = start_index, #state.messages do
            hud:DrawText(clean(state.messages[index]), white, x + 18, cursor_y, nil, 0.95, false)
            cursor_y = cursor_y + line_h
        end
        local input_y = y + panel_h - 42
        hud:DrawRect(header, x + 12, input_y - 6, panel_w - 24, 30)
        hud:DrawText("> " .. clean(chat_input) .. "_", white, x + 20, input_y, nil, 1.0, false)
        hud:DrawText("Click or Enter to chat   Esc: hide panel", muted, x + panel_w - 230, input_y - 26, nil, 0.85, false)
    end
end

local hook_installed = false
local hook_seen = false
local ensure_hud_reported = false
local function render_callback(context, size_x, size_y)
    if umg_text and umg_text:IsValid() then return end
    if not hook_seen then hook_seen = true; debug_log("HUD draw callback fired") end
    local hud = context and context:get() or context
    if not hud or not hud:IsValid() then return end
    local ok_draw, err = pcall(function()
        local sx = as_number(size_x)
        local sy = as_number(size_y)
        if sx <= 0 or sy <= 0 then return end
        draw(hud, sx, sy)
    end)
    if not ok_draw and not draw_error_reported then
        draw_error_reported = true
        debug_log("HUD draw error: " .. tostring(err))
        print("[LightyearAPOverlay] HUD draw error: " .. tostring(err) .. "\n")
    end
end

local function install_hud_hook()
    if hook_installed then return end
    local ok, pre, post = pcall(RegisterHook, "/Script/Engine.HUD:ReceiveDrawHUD", render_callback, function() end)
    local custom_ok = pcall(RegisterCustomEvent, "ReceiveDrawHUD", render_callback)
    if custom_ok then debug_log("custom ReceiveDrawHUD event registered") end
    if ok and pre ~= nil and post ~= nil then
        hook_installed = true
    end
end

local function ensure_hud()
    local controllers = FindAllOf("FarMechPlayerController") or {}
    local pc = FindFirstOf("FarMechPlayerController")
    for _, candidate in ipairs(controllers) do
        if candidate and candidate:IsValid() then pc = candidate; break end
    end
    if not pc or not pc:IsValid() then return nil end
    local hud = nil
    local ok, result = pcall(function() return pc:GetHUD() end)
    if ok and result and result:IsValid() then hud = result end
    if not hud then
        local hud_class = StaticFindObject("/Script/Engine.HUD")
        if hud_class and hud_class:IsValid() then
            local set_ok, set_err = pcall(function() pc:ClientSetHUD(hud_class) end)
            ok, result = pcall(function() return pc:GetHUD() end)
            if ok and result and result:IsValid() then hud = result end
            if not ensure_hud_reported then
                ensure_hud_reported = true
                debug_log("active HUD missing; ClientSetHUD ok=" .. tostring(set_ok) .. " err=" .. tostring(set_err) .. " spawned=" .. tostring(hud ~= nil))
            end
        elseif not ensure_hud_reported then
            ensure_hud_reported = true
            debug_log("active HUD missing and HUD class not found")
        end
    end
    if hud then
        pcall(function() hud.bShowHUD = true end)
        if not ensure_hud_reported then
            ensure_hud_reported = true
            debug_log("active HUD present: " .. tostring(hud:GetFullName()) .. " show=" .. tostring(hud.bShowHUD))
        end
        return hud
    end
    if not ensure_hud_reported then
        ensure_hud_reported = true
        debug_log("active player controller has no HUD actor")
    end
    return nil
end

bind_keys()
install_hud_hook()
LoopInGameThreadWithDelay(250, function()
    install_hud_hook()
    ensure_hud()
    refresh_state()
    local text_block = ensure_umg()
    local ui_ready = (text_block ~= nil) or hook_seen
    if state.login then
        if not login_ui_active and ui_ready then
            set_panel(true)
            active_field = "server"
            login_ui_active = true
        end
    else
        if login_ui_active then set_panel(false) end
        login_ui_active = false
    end
    position_umg()
    if text_block then set_umg_text(build_display_text()) end
end)
print("[LightyearAPOverlay] native HUD panel loaded\n")
