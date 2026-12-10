-- =====================================================================================
-- Pixelz preservation hotfix: adjustable camera distance (user request 2026-12-06: "camera is too close").
--
-- Camera (reverse-engineered): ProCamera2D orthographic camera. Normal size comes from
--   QianYi.Game.Hero.Consts.CameraSize_mobile (2.3) / CameraSize_computer (2.6) — static readonly, but plain statics
--   in IL2CPP and writable from xLua (verified on device). V_GameingMainService.Awake sets the size from them, and the
--   gameplay tweens return to them (playerDriveCar.reset, V_Player skill-2 power boom), so scaling these two values
--   zooms out everywhere. But skills, car, boom and level code animate the camera with DOTween tweens to absolute
--   sizes (traced with tools/frida/cam_trace.js: tweens 4.6 -> 2.65 and 7.1 -> 3.8 on a skill press, not catchable by
--   hooking the callers). User rule: "it should be ALWAYS as I've set". So when factor ~= 1 an enforcer on
--   XLuaManager.luaLateUpdate (an unused per-frame Lua hook of the game, runs after DOTween's Update) kills camera
--   tweens and puts the size back every frame. Factor 1.0 = original game behaviour, effects included.
-- UI: pause menu settings tab (scene level3, tab_bg_2). Left column, top row holds line_set (server line chooser,
--   normally hidden); we clone fps_set (title label + cycle button, NGUI UILabel/UIEventListener) into that slot
--   (or into the gap above the button grid if line_set is visible). Click cycles LEVELS, saved in PlayerPrefs.
-- =====================================================================================
local CZ = { version = 7, installed = false }
PixelzCamera = CZ

local Hero = CS.QianYi.Game.Hero
local UE = CS.UnityEngine
local LEVELS = { 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0 }   -- user: "up to 500%"
local PREF = "pixelz_camera_zoom_idx"
local function log(msg) UE.Debug.Log("[pixelz] " .. tostring(msg)) end

local base_m, base_c
local normal_base      -- the normal size this scene uses (mobile 2.3 or computer 2.6), seen at scene start
local idx = 1

local function factor() return LEVELS[idx] or 1.0 end

-- title in the game's own language (SaveUtil.getCurLang -> LANG_KEY), fonts cover all of these
local TITLES = { en = "Camera", cn = "镜头", tw = "鏡頭", jp = "カメラ", kr = "카메라", fr = "Caméra", de = "Kamera",
                 ru = "Камера", tr = "Kamera", pt = "Câmera", es = "Cámara" }
local function title_text()
    local ok, key = pcall(function() return Hero.SaveUtil.getCurLang():ToString() end)
    return ((ok and TITLES[key]) or TITLES.en) .. ", %"
end

local function value_text() return tostring(math.floor(factor() * 100 + 0.5)) end   -- percent; 3 chars fit the box

-- push the factor into the game: constants (next scene / tweens back to normal) + the live camera.
-- Live: ProCamera2D.SetScreenSize (private, instant; UpdateScreenSize is a coroutine that stalls in the pause menu,
-- timeScale 0). Only when the camera is at its normal size (not mid car/skill zoom effect); target is absolute.
-- live camera: recognise its normal size as base*f for one of the factors in `from` (1.0 = the scene just started:
-- the gameplay camera starts at the unscaled 2.3 regardless of Consts, verified on device) and set base*factor()
local function live(from)
    local ok, err = pcall(function()
        local cam = CS.Com.LuisPedroFonseca.ProCamera2D.ProCamera2D.Instance
        if cam == nil or cam:Equals(nil) or not cam.isActiveAndEnabled then log("camera zoom: no active ProCamera2D"); return end
        local cur = cam.ScreenSizeInWorldCoordinates.y / 2
        log(string.format("camera zoom: live size %.2f (camera %.2f), target x%.2f", cur, cam.GameCamera.orthographicSize, factor()))
        for _, f in ipairs(from) do
            for _, base in ipairs({ base_m, base_c }) do
                if math.abs(cur - base * f) < 0.05 then
                    normal_base = base
                    if math.abs(cur - base * factor()) > 0.001 then cam:SetScreenSize(base * factor()) end
                    return
                end
            end
        end
        log(string.format("camera zoom: live size %.2f is an effect zoom, next reset applies", cur))
    end)
    if not ok then log("camera zoom live apply error: " .. tostring(err)) end
end

local function apply(old_f)
    local C = Hero.Consts
    C.CameraSize_mobile = base_m * factor()
    C.CameraSize_computer = base_c * factor()
    if old_f ~= nil and old_f ~= factor() then live({ old_f, 1.0 }) end
end

-- enforcer: every frame, camera size = normal * factor (normal = mobile or computer size, picked at scene start)
local logged_fix = 0
local function enforce()
    local f = factor()
    if f == 1.0 then return end
    local cam = CS.MyGameGolbal.mainCamera
    if cam == nil or cam:Equals(nil) then return end
    local want = (normal_base or base_m) * f
    local size = cam.orthographicSize
    if math.abs(size - want) < 0.001 then return end
    CS.DG.Tweening.DOTween.Kill(cam)
    local pc = CS.Com.LuisPedroFonseca.ProCamera2D.ProCamera2D.Instance
    if pc ~= nil and not pc:Equals(nil) then pc:SetScreenSize(want) else cam.orthographicSize = want end
    if logged_fix < 20 then logged_fix = logged_fix + 1; log(string.format("camera zoom enforcer: %.2f -> %.2f", size, want)) end
end

local function start_watchdog()
    local ok, err = pcall(function()
        xlua.private_accessible(CS.XLuaManager)
        local mgr = CS.XLuaManager.Instance
        local prev = mgr.luaLateUpdate
        if prev ~= nil then log("camera zoom: XLuaManager.luaLateUpdate already set, enforcer chained") end
        mgr.luaLateUpdate = function()
            if prev ~= nil then prev() end
            local ok2, err2 = pcall(enforce)
            if not ok2 then log("camera zoom enforcer error: " .. tostring(err2)) end
        end
    end)
    if not ok then log("camera zoom enforcer not started: " .. tostring(err)) end
end

local function set_label(go, text)
    if go == nil then return end
    local lbl = go:GetComponent(typeof(CS.UILabel))
    if lbl ~= nil and not lbl:Equals(nil) then lbl.text = text end
end

local function build_ui(root)
    local fpsBtn = root.uiPauseFpsBtn
    if fpsBtn == nil or fpsBtn:Equals(nil) then return end
    local fpsSet = fpsBtn.transform.parent
    local panel = fpsSet.parent
    if panel:Find("pixelz_cam_set") ~= nil then return end      -- already built for this menu instance

    local clone = UE.Object.Instantiate(fpsSet.gameObject)
    clone.transform:SetParent(panel, false)
    clone.name = "pixelz_cam_set"
    -- no localisation rewrites and no fps relabel on our copy
    local langs = clone:GetComponentsInChildren(typeof(Hero.V_UI_STATIC_LANG_SET), true)
    for i = 0, langs.Length - 1 do UE.Object.DestroyImmediate(langs[i]) end

    local line = panel:Find("line_set")
    local p = fpsSet.localPosition
    if line ~= nil and not line.gameObject.activeSelf then
        clone.transform.localPosition = line.localPosition
    else
        clone.transform.localPosition = UE.Vector3(p.x, p.y - 57, p.z)
    end
    clone.transform.localScale = fpsSet.localScale
    clone:SetActive(true)

    local btn = clone.transform:Find(fpsBtn.name)
    local txt = clone.transform:Find("fps_txt")
    if txt ~= nil then txt.name = "pixelz_cam_txt"; set_label(txt.gameObject, title_text()) end
    if btn == nil then log("camera ui: button not found"); return end
    btn.name = "pixelz_cam_btn"
    local val
    for i = 1, 3 do
        local v = btn:Find("fps_val_" .. i)
        if v ~= nil then
            v.name = "pixelz_cam_val_" .. i
            if i == 1 then val = v.gameObject; v.gameObject:SetActive(true) else v.gameObject:SetActive(false) end
        end
    end
    set_label(val, value_text())

    local uib = btn:GetComponent(typeof(CS.UIButton))
    if uib ~= nil and not uib:Equals(nil) and uib.onClick ~= nil then uib.onClick:Clear() end
    CS.UIEventListener.Get(btn.gameObject).onClick = function(_)
        local old = factor()
        idx = idx % #LEVELS + 1
        UE.PlayerPrefs.SetInt(PREF, idx)
        UE.PlayerPrefs.Save()
        apply(old)
        set_label(val, value_text())
        pcall(function() CS.Audio_Util.Play("ui_click") end)
        log("camera zoom " .. value_text())
    end
    log("camera zoom button added (" .. value_text() .. ")")
end

function CZ.install()
    if CZ.installed then return end
    local C = Hero.Consts
    base_m, base_c = C.CameraSize_mobile, C.CameraSize_computer
    idx = UE.PlayerPrefs.GetInt(PREF, 1)
    if LEVELS[idx] == nil then idx = 1 end
    apply(nil)
    xlua.private_accessible(Hero.V_Gameing_UI_Root)
    xlua.private_accessible(CS.Com.LuisPedroFonseca.ProCamera2D.ProCamera2D)
    util.hotfix_ex(Hero.V_Gameing_UI_Root, "initPause", function(self, ...)
        self:initPause(...)
        local ok, err = pcall(build_ui, self)
        if not ok then log("camera ui error: " .. tostring(err)) end
        live({ 1.0, factor() })                      -- gameplay UI just started: scale the fresh camera
    end)
    start_watchdog()
    CZ.installed = true
    log(string.format("camera zoom hotfix v%d installed (base %.2f/%.2f, x%.2f)", CZ.version, base_m, base_c, factor()))
end

PixelzModules = PixelzModules or {}
table.insert(PixelzModules, CZ)

return CZ
