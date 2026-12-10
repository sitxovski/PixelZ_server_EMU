-- =====================================================================================
-- Pixelz preservation hotfix: frame-rate option labels 30/35/40 -> 60/90/120.
-- The frame rates themselves are changed natively (tools/patch_culture.py, FPS_SITES): resetFps / changeFpsVal /
-- Main.Awake now pass 60/90/120 to Application.targetFrameRate. This module only relabels the pause-menu options.
-- Scene level3 (reverse-engineered with UnityPy): GameObjects fps_val_1/2/3 = V_Gameing_UI_Root.uiPauseFpsVal1..3,
-- each with an NGUI UILabel ("30"/"35"/"40") + V_UI_STATIC_LANG_SET, which on Start/setLang rewrites the label from
-- its initial text. So: hook V_UI_STATIC_LANG_SET.setLang (after it runs) and resetFps (labels already started).
-- =====================================================================================
local FX = { version = 2, installed = false }
PixelzFps = FX

local Hero = CS.QianYi.Game.Hero
local MAP = { ["30"] = "60", ["35"] = "90", ["40"] = "120" }
local function log(msg) CS.UnityEngine.Debug.Log("[pixelz] " .. tostring(msg)) end

local function fix_label(lbl, where)
    if lbl == nil or lbl:Equals(nil) then return 0 end
    local name = lbl.gameObject.name
    if string.sub(name, 1, 8) ~= "fps_val_" then return 0 end
    local old = lbl.text or ""
    local new = string.gsub(old, "%d+", function(d) return MAP[d] or d end)
    if new == old then return 0 end
    lbl.text = new
    log("fps label " .. name .. " (" .. where .. "): " .. old .. " -> " .. new)
    return 1
end

local function relabel(root)
    local n = 0
    for _, name in ipairs({ "uiPauseFpsVal1", "uiPauseFpsVal2", "uiPauseFpsVal3" }) do
        local go = root[name]
        if go ~= nil and not go:Equals(nil) then
            local labels = go:GetComponentsInChildren(typeof(CS.UILabel), true)
            for i = 0, labels.Length - 1 do n = n + fix_label(labels[i], "resetFps") end
        end
    end
    return n
end

function FX.install()
    if FX.installed then return end
    xlua.private_accessible(Hero.V_Gameing_UI_Root)
    xlua.private_accessible(Hero.V_UI_STATIC_LANG_SET)
    util.hotfix_ex(Hero.V_UI_STATIC_LANG_SET, "setLang", function(self)
        self:setLang()
        local ok, err = pcall(fix_label, self.cur_label, "setLang")
        if not ok then log("fps relabel error: " .. tostring(err)) end
    end)
    util.hotfix_ex(Hero.V_Gameing_UI_Root, "resetFps", function(self)
        self:resetFps()
        local ok, n = pcall(relabel, self)          -- idempotent: 60/90/120 are not in MAP
        if not ok then log("fps relabel error: " .. tostring(n)) end
    end)
    FX.installed = true
    log("fps120 hotfix v" .. FX.version .. " installed")
end

PixelzModules = PixelzModules or {}
table.insert(PixelzModules, FX)

return FX
