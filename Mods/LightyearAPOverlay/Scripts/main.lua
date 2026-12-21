-- Native in-game Archipelago connection/chat panel rendered by the Unreal HUD.
-- Reads state from the local sidecar mailbox and writes UI requests as files.
local base = "Z:\\home\\ellise\\workspace\\lightyear-archipelago\\data\\runtime\\ui\\"
local state_path = base .. "state.txt"
local request_dir = base .. "requests\\"

local state = {status_state = "", status_text = "Starting Archipelago...", login = false, default_server = "", default_slot = "", default_password = "", world_id = "", messages = {}}
local panel_visible = false
local panel_focused = false
local chat_input = ""
local active_field = "server"
local fields = {server = "", slot = "", password = ""}
local request_counter = 0
local draw_error_reported = false
local last_world_id = nil
local last_pause_open = nil
local state_initialized = false
local last_message_count = 0
local last_message_tail = ""
local display_until = 0
local DISPLAY_SECONDS = 8
local last_panel = {x = 0, y = 0, w = 0, h = 0}
local umg_owner, umg_canvas, umg_text, umg_slot = nil, nil, nil, nil
local umg_reported = false
local umg_created_reported = false
local hud_ui, pause_ui = nil, nil
local update_umg = function() end

local PANEL_W, PANEL_H = 560, 216
local PANEL_MARGIN, PANEL_TOP = 30, 188
local ROW_Y = {server = 40, slot = 78, password = 116}
local BUTTON_Y = 158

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
    local next_state = {status_state = "", status_text = "", login = false, default_server = "", default_slot = "", default_password = "", world_id = "", messages = {}}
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
    if state.world_id ~= last_world_id then
        last_world_id = state.world_id
        fields.server = state.default_server or ""
        fields.slot = state.default_slot or ""
        fields.password = state.default_password or ""
    end
    local new_message = false
    local msg_count = #state.messages
    local msg_tail = msg_count > 0 and state.messages[msg_count] or ""
    if state_initialized then
        if msg_count > last_message_count then
            new_message = true
        elseif msg_count == last_message_count and msg_count > 0 and msg_tail ~= last_message_tail then
            new_message = true
        end
    end
    state_initialized = true
    last_message_count = msg_count
    last_message_tail = msg_tail
    return new_message
end

local function set_game_input_blocked(blocked)
    local pc = FindFirstOf("FarMechPlayerController")
    if not pc or not pc:IsValid() then return end
    pcall(function() pc:SetIgnoreMoveInput(blocked) end)
    pcall(function() pc:SetIgnoreLookInput(blocked) end)
end

local function set_focus_to_game_viewport()
    local lib = StaticFindObject("/Script/UMG.Default__WidgetBlueprintLibrary")
    if lib and lib:IsValid() then
        pcall(function() lib:SetFocusToGameViewport() end)
    end
end

local function set_panel_focused(focused)
    if not panel_visible then focused = false end
    panel_focused = focused and true or false
    set_game_input_blocked(panel_focused)
    if panel_focused then set_focus_to_game_viewport() end
    update_umg()
end

local function get_viewport_scale(pc)
    local scale = 1
    local lib = StaticFindObject("/Script/UMG.Default__WidgetLayoutLibrary")
    if lib and lib:IsValid() then
        local ok, value = pcall(function() return lib:GetViewportScale(pc) end)
        if ok and type(value) == "number" and value > 0 then scale = value end
    end
    return scale
end

local function get_mouse_position()
    local pc = FindFirstOf("FarMechPlayerController")
    if not pc or not pc:IsValid() then return nil, nil end
    local out = {}
    local ok = pcall(function() return pc:GetMousePosition(out, out) end)
    if not ok then return nil, nil end
    local x, y = out.LocationX, out.LocationY
    if type(x) == "number" and type(y) == "number" then
        local scale = get_viewport_scale(pc)
        return x / scale, y / scale
    end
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
    if not visible then panel_focused = false end
    set_game_input_blocked(panel_focused and panel_visible)
    if visible then
        refresh_state()
        if state.login then active_field = (fields.server == "" and "server") or (fields.slot == "" and "slot") or "server" end
    end
    update_umg()
end

local function submit_login()
    if fields.server == "" or fields.slot == "" then
        state.status_text = "Server and slot are required."
        return
    end
    if write_request("connect", fields.server, fields.slot, fields.password) then
        state.status_text = "Connecting..."
        active_field = "server"
    else
        state.status_text = "Sidecar mailbox is not ready."
    end
    update_umg()
end

local function submit_chat()
    if chat_input == "" then return end
    if write_request("say", chat_input) then chat_input = "" end
    update_umg()
end

local function append_text(text)
    if not panel_visible or not panel_focused then return end
    if state.login then
        if active_field == "server" or active_field == "slot" then
            if #fields[active_field] < 120 then fields[active_field] = fields[active_field] .. text end
        elseif active_field == "password" then
            if #fields.password < 120 then fields.password = fields.password .. text end
        end
    else
        if #chat_input < 240 then chat_input = chat_input .. text end
    end
    update_umg()
end

local function backspace()
    if not panel_visible or not panel_focused then return end
    local function trim(value)
        if #value == 0 then return value end
        return value:sub(1, -2)
    end
    if state.login then
        fields[active_field] = trim(fields[active_field])
    else
        chat_input = trim(chat_input)
    end
    update_umg()
end

local function cycle_field()
    if not panel_visible or not panel_focused or not state.login then return end
    if active_field == "server" then active_field = "slot"
    elseif active_field == "slot" then active_field = "password"
    else active_field = "server" end
    update_umg()
end

local function on_return()
    if not panel_visible or not panel_focused then return end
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

local function bind_char(key, plain, shifted)
    RegisterKeyBind(key, function() append_text(plain) end)
    if shifted then
        RegisterKeyBind(key, {ModifierKey.SHIFT}, function() append_text(shifted) end)
    end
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
                if type(w) == "number" and type(h) == "number" and w > 0 and h > 0 then
                    local scale = get_viewport_scale(pc)
                    return w / scale, h / scale
                end
            end
        end
        local out = {}
        local ok = pcall(function() return pc:GetViewportSize(out, out) end)
        if ok and type(out.SizeX) == "number" and type(out.SizeY) == "number" and out.SizeX > 0 then
            local scale = get_viewport_scale(pc)
            return out.SizeX / scale, out.SizeY / scale
        end
    end
    return 2000, 1126
end

local function make_widget(class_path, outer)
    local cls = StaticFindObject(class_path)
    if not cls or not cls:IsValid() then return nil end
    local ok, widget = pcall(function()
        return StaticConstructObject(cls, outer, 0, 0, 0, nil, false, false, nil)
    end)
    if ok then return widget end
    return nil
end

local function set_font_size(widget, size)
    if not widget or not widget:IsValid() then return end
    local ok, err = pcall(function()
        local font = widget.Font
        font.Size = size
        widget:SetFont(font)
    end)
    if not ok then
        local ok2, err2 = pcall(function() widget:SetFont({Size = size}) end)
        if not ok2 then debug_log("font size error: " .. tostring(err) .. " / " .. tostring(err2)) end
    end
end

local function create_text(outer, text, size)
    local widget = make_widget("/Script/UMG.TextBlock", outer)
    if not widget then return nil end
    pcall(function() widget:SetText(FText(text)) end)
    pcall(function() widget:SetShadowColorAndOpacity({R=0, G=0, B=0, A=0.8}) end)
    pcall(function() widget:SetShadowOffset({X=1, Y=1}) end)
    set_font_size(widget, size or 12)
    return widget
end

local function create_border(outer, color)
    local widget = make_widget("/Script/UMG.Border", outer)
    if not widget then return nil end
    pcall(function() widget:SetBrushColor(color) end)
    return widget
end

local function set_widget_visible(widget, visible)
    if not widget or not widget:IsValid() then return end
    local value = visible and 0 or 1
    local ok = pcall(function() widget:SetVisibility(value) end)
    if not ok then pcall(function() widget.Visibility = value end) end
end

local function add_element(surface, widget, dx, dy, width, height, z, group)
    if not widget or not widget:IsValid() then return nil end
    local ok, slot = pcall(function() return surface.canvas:AddChildToCanvas(widget) end)
    if not ok or not slot or not slot:IsValid() then return nil end
    local element = {widget = widget, slot = slot, dx = dx, dy = dy, w = width, h = height, group = group}
    surface.elements[#surface.elements + 1] = element
    element.slot:SetAutoSize(false)
    element.slot:SetSize({X = width, Y = height})
    element.slot:SetZOrder(z)
    return element
end

local function position_umg(surface)
    if not surface then return end
    local vw, vh = get_viewport_size()
    local width, height = PANEL_W, PANEL_H
    local x = math.max(24, vw - width - PANEL_MARGIN)
    local y = PANEL_TOP
    if y + height > vh - 24 then y = math.max(24, vh - height - 24) end
    for _, element in ipairs(surface.elements) do
        if element.widget and element.widget:IsValid() and element.slot and element.slot:IsValid() then
            pcall(function()
                element.slot:SetAnchors({Minimum = {X = 1, Y = 0}, Maximum = {X = 1, Y = 0}})
                element.slot:SetAlignment({X = 0, Y = 0})
                element.slot:SetPosition({X = element.dx - width - PANEL_MARGIN, Y = y + element.dy})
                element.slot:SetSize({X = element.w, Y = element.h})
            end)
        end
    end
    last_panel.x, last_panel.y, last_panel.w, last_panel.h = x, y, width, height
end

local function build_surface(canvas, outer, label, owner)
    local panel_bg = create_border(outer, {R=0.16, G=0.18, B=0.20, A=0.95})
    if not panel_bg then
        debug_log("Border widget creation failed on " .. tostring(label))
        return nil
    end
    local surface = {canvas = canvas, elements = {}, label = label, owner = owner}
    local function register(widget, dx, dy, w, h, z, group)
        local element = add_element(surface, widget, dx, dy, w, h, z, group)
        if not element then debug_log("failed to add UMG widget group=" .. tostring(group) .. " surface=" .. tostring(label)) end
        return widget
    end
    surface.panel_bg = register(panel_bg, 0, 0, PANEL_W, PANEL_H, 900, "panel")
    surface.status = register(create_text(outer, "Archipelago  Status: Not Connected", 14), 18, 10, PANEL_W - 36, 22, 902, "panel")
    pcall(function() surface.status:SetAutoWrapText(true) end)
    local rows = {
        {id = "server", label = "Host:", y = ROW_Y.server},
        {id = "slot", label = "PlayerName:", y = ROW_Y.slot},
        {id = "password", label = "Password:", y = ROW_Y.password},
    }
    surface.labels = {}
    surface.field_bgs = {}
    surface.field_texts = {}
    for _, row in ipairs(rows) do
        surface.labels[row.id] = register(create_text(outer, row.label, 12), 20, row.y + 6, 116, 18, 902, "login")
        surface.field_bgs[row.id] = register(create_border(outer, {R=0.30, G=0.33, B=0.36, A=1}), 140, row.y, PANEL_W - 160, 28, 901, "login")
        surface.field_texts[row.id] = register(create_text(outer, "", 12), 150, row.y + 5, PANEL_W - 180, 18, 902, "login")
    end
    surface.button_bg = register(create_border(outer, {R=0.40, G=0.43, B=0.46, A=1}), 20, BUTTON_Y, 110, 30, 901, "login")
    surface.button_text = register(create_text(outer, "Connect", 12), 52, BUTTON_Y + 6, 90, 18, 902, "login")
    surface.login_hint = register(create_text(outer, "Click panel to interact", 10), 145, BUTTON_Y + 7, PANEL_W - 165, 18, 902, "login")
    surface.chat_text = register(create_text(outer, "", 11), 20, 40, PANEL_W - 40, 116, 902, "chat")
    pcall(function() surface.chat_text:SetAutoWrapText(true) end)
    surface.chat_input_bg = register(create_border(outer, {R=0.28, G=0.31, B=0.34, A=1}), 16, 162, PANEL_W - 32, 30, 901, "chat")
    surface.chat_input_text = register(create_text(outer, "> ", 12), 26, 168, PANEL_W - 52, 20, 902, "chat")
    surface.chat_hint = register(create_text(outer, "Click panel to interact", 10), 20, 196, PANEL_W - 40, 18, 902, "chat")
    position_umg(surface)
    return surface
end

local function ensure_umg()
    if hud_ui then return hud_ui end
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
    local outer = widget.WidgetTree or widget
    hud_ui = build_surface(canvas, outer, "hud", widget)
    if hud_ui and not umg_created_reported then
        umg_created_reported = true
        local vw, vh = get_viewport_size()
        local pc = FindFirstOf("FarMechPlayerController")
        local scale = pc and get_viewport_scale(pc) or 1
        debug_log("UMG form created on " .. tostring(canvas:GetFullName()) .. " viewport=" .. tostring(vw) .. "x" .. tostring(vh) .. " scale=" .. tostring(scale) .. " elements=" .. tostring(#hud_ui.elements))
    end
    return hud_ui
end

local function compact_status()
    local text = clean(state.status_text)
    if state.status_state == "needs_connection" then return "Not Connected" end
    return text
end

local function render_surface(surface, show_panel)
    if not surface then return end
    local login = state.login
    for _, element in ipairs(surface.elements) do
        local group = element.group
        local visible = false
        if group == "panel" then visible = show_panel
        elseif group == "login" then visible = show_panel and login
        elseif group == "chat" then visible = show_panel and not login
        end
        set_widget_visible(element.widget, visible)
    end
    if not show_panel then return end
    pcall(function() surface.status:SetText(FText("Archipelago  Status: " .. compact_status())) end)
    if login then
        local values = {
            server = fields.server,
            slot = fields.slot,
            password = string.rep("*", #fields.password),
        }
        for _, id in ipairs({"server", "slot", "password"}) do
            local value = values[id]
            if panel_focused and active_field == id then value = value .. "_" end
            pcall(function() surface.field_texts[id]:SetText(FText(clean(value))) end)
            local active = panel_focused and active_field == id
            local color = active and {R=0.36, G=0.43, B=0.50, A=1} or {R=0.28, G=0.31, B=0.34, A=1}
            pcall(function() surface.field_bgs[id]:SetBrushColor(color) end)
        end
        local hint = panel_focused and "Tab/Enter: next or connect   Click outside: release"
            or (last_pause_open and "Click panel to interact" or "Open pause menu to interact")
        pcall(function() surface.login_hint:SetText(FText(hint)) end)
    else
        local lines = {}
        local max_lines = 8
        local start_index = math.max(1, #state.messages - max_lines + 1)
        for index = start_index, #state.messages do lines[#lines + 1] = clean(state.messages[index]) end
        pcall(function() surface.chat_text:SetText(FText(table.concat(lines, "\n"))) end)
        local suffix = panel_focused and "_" or ""
        pcall(function() surface.chat_input_text:SetText(FText("> " .. clean(chat_input) .. suffix)) end)
        local hint = panel_focused and "Enter: send   Click outside: release"
            or (last_pause_open and "Click panel to interact" or "Open pause menu to interact")
        pcall(function() surface.chat_hint:SetText(FText(hint)) end)
    end
end

update_umg = function()
    local pause_open = last_pause_open and true or false
    render_surface(hud_ui, panel_visible and not pause_open)
    render_surface(pause_ui, panel_visible and pause_open)
end

local function on_click()
    local mx, my = get_mouse_position()
    if not mx or not panel_visible or not last_pause_open then return end
    local r = last_panel
    local inside = mx >= r.x and mx <= r.x + r.w and my >= r.y and my <= r.y + r.h
    if not inside then
        if panel_focused then set_panel_focused(false) end
        return
    end
    if not panel_focused then set_panel_focused(true) end
    if state.login then
        local field_y = my - r.y
        if mx >= r.x + 140 and mx <= r.x + r.w - 20 then
            if field_y >= ROW_Y.server and field_y < ROW_Y.server + 28 then active_field = "server"
            elseif field_y >= ROW_Y.slot and field_y < ROW_Y.slot + 28 then active_field = "slot"
            elseif field_y >= ROW_Y.password and field_y < ROW_Y.password + 28 then active_field = "password" end
        end
        if mx >= r.x + 20 and mx <= r.x + 130 and my >= r.y + BUTTON_Y and my <= r.y + BUTTON_Y + 30 then
            submit_login()
        end
    end
    update_umg()
end

local function widget_is_visible(widget)
    if not widget or not widget:IsValid() then return false end
    local ok, vis = pcall(function() return widget:GetVisibility() end)
    if ok and type(vis) == "number" then
        return vis == 0 or vis == 3 or vis == 4
    end
    return true
end

local function user_widget_active(widget)
    if not widget or not widget:IsValid() then return false end
    local ok_vp, in_viewport = pcall(function() return widget:IsInViewport() end)
    if ok_vp and type(in_viewport) == "boolean" and not in_viewport then return false end
    return widget_is_visible(widget)
end

local function get_pause_menu_open()
    local pc = FindFirstOf("FarMechPlayerController")
    local game_menu_present = false
    local game_menu_active = false
    if pc and pc:IsValid() then
        local ok_gm, menu = pcall(function() return pc.GameMenu end)
        if ok_gm and menu and menu:IsValid() then
            game_menu_present = true
            game_menu_active = user_widget_active(menu)
        end
    end
    if game_menu_active then return true, "pc.GameMenu" end

    local pause_widget = FindFirstOf("Widget_PauseMenu_C")
    local widget_present = pause_widget and pause_widget:IsValid() and true or false
    local widget_active = user_widget_active(pause_widget)
    if widget_active then return true, "pause_widget" end

    local player_state = FindFirstOf("BP_FarMechPlayerState_C")
    local in_menu = false
    if player_state and player_state:IsValid() then
        local ok, value = pcall(function() return player_state.IsInMenu end)
        if ok then in_menu = value and true or false end
    end
    local game_paused = false
    if pc and pc:IsValid() then
        local lib = StaticFindObject("/Script/Engine.Default__GameplayStatics")
        if lib and lib:IsValid() then
            local ok, value = pcall(function() return lib:IsGamePaused(pc) end)
            if ok then game_paused = value and true or false end
        end
    end
    if in_menu and game_paused then return true, "player_state+paused" end
    return false, "game_menu=" .. tostring(game_menu_present) .. "/" .. tostring(game_menu_active)
        .. " widget=" .. tostring(widget_present) .. "/" .. tostring(widget_active)
        .. " in_menu=" .. tostring(in_menu) .. " paused=" .. tostring(game_paused)
end

local function get_active_pause_menu()
    local pc = FindFirstOf("FarMechPlayerController")
    if pc and pc:IsValid() then
        local ok, menu = pcall(function() return pc.GameMenu end)
        if ok and menu and menu:IsValid() and user_widget_active(menu) then return menu end
    end
    local pause_widget = FindFirstOf("Widget_PauseMenu_C")
    if pause_widget and pause_widget:IsValid() and user_widget_active(pause_widget) then return pause_widget end
    return nil
end

local function pause_menu_canvas(menu)
    if not menu or not menu:IsValid() then return nil end
    local ok, canvas = pcall(function() return menu.CanvasPanel_0 end)
    if ok and canvas and canvas:IsValid() then return canvas end
    local ok_tree, tree = pcall(function() return menu.WidgetTree end)
    if ok_tree and tree and tree:IsValid() then
        local ok_root, root = pcall(function() return tree.RootWidget end)
        if ok_root and root and root:IsValid() then
            local ok_canvas, is_canvas = pcall(function() return root:IsA("/Script/UMG.CanvasPanel") end)
            if ok_canvas and is_canvas then return root end
        end
    end
    return nil
end

local function ensure_pause_umg()
    local menu = get_active_pause_menu()
    if not menu then return nil end
    local ok_name, menu_name = pcall(function() return menu:GetFullName() end)
    if not ok_name then menu_name = tostring(menu) end
    if pause_ui and pause_ui.owner and pause_ui.owner:IsValid() and pause_ui.owner_name == menu_name then
        return pause_ui
    end
    local canvas = pause_menu_canvas(menu)
    if not canvas then
        debug_log("pause menu has no usable canvas")
        return nil
    end
    local outer = menu.WidgetTree or menu
    pause_ui = build_surface(canvas, outer, "pause", menu)
    if pause_ui then
        pause_ui.owner_name = menu_name
        debug_log("UMG pause form created on " .. tostring(canvas:GetFullName()) .. " elements=" .. tostring(#pause_ui.elements))
    end
    return pause_ui
end

local function bind_keys()
    RegisterKeyBind(Key.LEFT_MOUSE_BUTTON, on_click)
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
    local panel_w, panel_h = PANEL_W, PANEL_H
    local x = math.max(24, sx - panel_w - PANEL_MARGIN)
    local y = PANEL_TOP
    if y + panel_h > sy - 24 then y = math.max(24, sy - panel_h - 24) end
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

    if not panel_visible then return end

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
    if hud_ui then return end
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
    local ui = ensure_umg()
    local new_message = refresh_state()
    local now = os.time()
    if new_message and not state.login then
        display_until = now + DISPLAY_SECONDS
    end
    local pause_open, pause_source = get_pause_menu_open()
    if pause_open ~= last_pause_open then
        last_pause_open = pause_open
        debug_log("pause menu " .. (pause_open and "opened" or "closed") .. " source=" .. tostring(pause_source))
        if pause_open then
            ensure_pause_umg()
            set_panel(true)
        else
            set_panel_focused(false)
        end
    elseif pause_open then
        ensure_pause_umg()
    end
    local should_show = pause_open or now < display_until
    if should_show and not panel_visible then
        set_panel(true)
    elseif not should_show and panel_visible then
        set_panel(false)
    end
    if ui then
        position_umg(hud_ui)
        position_umg(pause_ui)
        update_umg()
    end
end)
print("[LightyearAPOverlay] native HUD panel loaded\n")
