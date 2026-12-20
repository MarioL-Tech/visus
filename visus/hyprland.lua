-- Start with a safe EDID mode, then choose from what the TV advertises.
hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1 })
hl.config({
    -- wtype assigns its first symbol (including Tab) keycode 1. Looking
    -- that up on the physical layout would fire Chrome's Escape binding.
    input = { kb_layout = "de", follow_mouse = 0, resolve_binds_by_sym = true },
    general = { gaps_in = 0, gaps_out = 0, border_size = 0 },
    animations = { enabled = false },
    misc = { disable_hyprland_logo = true, disable_splash_rendering = true,
             key_press_enables_dpms = true, mouse_move_enables_dpms = true },
    ecosystem = { no_update_news = true, no_donation_nag = true },
})

local started = false
hl.on("hyprland.start", function()
    started = true
    hl.exec_cmd("visus-display auto")
    hl.exec_cmd("visus-dashboard")
end)
hl.on("monitor.added", function()
    if started then hl.exec_cmd("visus-display auto") end
end)

hl.bind("Home", hl.dsp.exec_cmd("visus-wake-key home"))
hl.bind("XF86HomePage", hl.dsp.exec_cmd("visus-wake-key home"))
-- Zero relative air-mouse motion without disabling a combined USB keyboard.
-- In D-pad mode a remote that sends a left click for OK still activates focus.
local clickOK = hl.bind("mouse:272", hl.dsp.exec_cmd("visus-wake-key ok"))
local clickBack = hl.bind("mouse:273", hl.dsp.exec_cmd("visus-wake-key back"))
local pointer = false
local function setPointer(enabled)
    pointer = enabled
    clickOK:set_enabled(not enabled)
    clickBack:set_enabled(not enabled)
    hl.config({
        cursor = { invisible = not enabled },
        input = { accel_profile = enabled and "adaptive" or "custom 1 0 0",
                  scroll_factor = enabled and 1 or 0 },
    })
end
function visusTogglePointer()
    setPointer(not pointer)
end
setPointer(false)
hl.bind("SUPER + P", visusTogglePointer)

-- USB air remotes: leave normal arrows, Enter and Escape native.
-- Translate consumer keys even when a fullscreen client has keyboard focus.
local function remote(key, button, repeatable)
    local cmd = [[visusctl handset.press '{"button":"]] .. button .. [["}']]
    if button == "ok" or button == "back" or button == "menu" then
        cmd = "visus-wake-key " .. button
    end
    hl.bind(key, hl.dsp.exec_cmd(cmd), { repeating = repeatable == true })
end
remote("XF86OK", "ok")
remote("XF86Select", "ok")
remote("XF86Back", "back")
remote("mouse:275", "back")
remote("Menu", "menu")
remote("XF86MenuKB", "menu")
remote("XF86RootMenu", "menu")
remote("XF86MediaTopMenu", "menu")
remote("XF86AudioRaiseVolume", "up", true)
remote("XF86AudioLowerVolume", "down", true)
remote("XF86AudioMute", "mute")
remote("XF86AudioPlay", "playpause")
remote("XF86AudioPause", "playpause")
remote("XF86AudioStop", "stop")
remote("XF86AudioRewind", "rewind")
remote("XF86AudioForward", "forward")
-- Recovery without a visible dashboard.
-- Bypass both the app's key handling and Core if a player gets stuck.
hl.bind("SUPER + Escape", hl.dsp.window.close())
hl.bind("SUPER + F", hl.dsp.exec_cmd("visus-display fullhd"))
hl.bind("SUPER + Q", hl.dsp.exit())

-- Only regular Chrome windows use field navigation. Release arrows and
-- Escape while a Visus menu or keyboard owns focus. Alt+Left stays native.
local browserKeys = {}
for _, key in ipairs({ "Up", "Down", "Left", "Right", "Escape" }) do
    local cmd = [[visusctl handset.browser '{"key":"]] .. key .. [["}']]
    local binding = hl.bind(key, hl.dsp.exec_cmd(cmd))
    binding:set_enabled(false)
    table.insert(browserKeys, binding)
end
function visusBrowserKeys(enabled)
    for _, binding in ipairs(browserKeys) do
        binding:set_enabled(enabled)
    end
end
