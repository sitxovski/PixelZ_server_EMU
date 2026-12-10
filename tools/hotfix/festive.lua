-- =====================================================================================
-- Pixelz preservation hotfix: festive windows (Christmas / New Year / Halloween / decor)
-- driven by the server instead of the dates hard-coded into the v1.070 client (2019-2021).
--
-- Window source, first match wins:
--   1. login response field  data.festive_calendar  (our server), e.g.
--      {"christmas":[1798156800,1798588800], "newyear":[...], "decor":[...], "halloween":[...]}
--      unix seconds UTC, [start, end). A key that is missing or [0,0] = off.
--   2. file <persistentDataPath>/pixelz_festive.json with the same JSON (offline / testing)
--   3. built-in yearly calendar (DEFAULTS below, month/day in UTC)
--
-- How: each original method runs unchanged, but with MyGameGolbal.gb_server_time temporarily
-- set to a moment inside the original 2019/2020 window, so NPCs, decorations and effects behave
-- exactly as the developers made them. The real time is restored right after the call.
-- Hooked: MainGame_1.loginToServerSuccCallBack, Map_998_Jie_Ri_Load.Start,
--         V_Gameing_UI_MAP.updateBigMapReward, Map_99X_Load.Start / getNoticeTimeSucc.
-- =====================================================================================
local PF = { version = 2, server = nil, file = nil, installed = false }
PixelzFestive = PF
-- Shared login hook: other Pixelz modules append fn(loginData) here instead of hot-fixing
-- MainGame_1.loginToServerSuccCallBack themselves (a second xlua.hotfix on the same method would replace this one).
PixelzLoginListeners = PixelzLoginListeners or {}

local DateTime = CS.System.DateTime
local G = CS.MyGameGolbal
local Hero = CS.QianYi.Game.Hero

-- month, day (start)  ->  month, day (end, exclusive); wraps over New Year when end < start
local DEFAULTS = {
    halloween = { 10, 24, 11, 8 },
    decor     = { 12, 1,  1,  8 },
    christmas = { 12, 23, 12, 28 },
    newyear   = { 12, 28, 1,  3 },
}

local function log(msg) CS.UnityEngine.Debug.Log("[pixelz] " .. tostring(msg)) end

local EPOCH = DateTime(1970, 1, 1, 0, 0, 0)
local function now_dt() return G.gb_server_time end
local function now_unix() return now_dt():Subtract(EPOCH).TotalSeconds end

local function in_range(t, a, b) return DateTime.Compare(t, a) >= 0 and DateTime.Compare(t, b) < 0 end

local function md_active(w, t)
    local y = t.Year
    local function mk(yy, m, d) return DateTime(yy, m, d, 0, 0, 0) end
    if w[1] * 100 + w[2] <= w[3] * 100 + w[4] then
        return in_range(t, mk(y, w[1], w[2]), mk(y, w[3], w[4]))
    end
    return in_range(t, mk(y, w[1], w[2]), mk(y + 1, w[3], w[4]))
        or in_range(t, mk(y - 1, w[1], w[2]), mk(y, w[3], w[4]))
end

local function table_active(tbl, name)
    local w = tbl[name]
    if type(w) ~= "table" or #w < 2 then return false end
    local a, b = tonumber(w[1]), tonumber(w[2])
    if a == nil or b == nil then return false end   -- malformed window: off (callers run outside pcall)
    local n = now_unix()
    return n >= a and n < b
end

function PF.active(name)
    if PF.server then return table_active(PF.server, name) end
    if PF.file then return table_active(PF.file, name) end
    local w = DEFAULTS[name]
    return w ~= nil and md_active(w, now_dt())
end

function PF.state()
    return string.format("source=%s christmas=%s newyear=%s decor=%s halloween=%s now=%s",
        PF.server and "server" or (PF.file and "file" or "defaults"),
        tostring(PF.active("christmas")), tostring(PF.active("newyear")),
        tostring(PF.active("decor")), tostring(PF.active("halloween")), tostring(now_dt()))
end

local function load_file()
    local ok, err = pcall(function()
        local p = CS.System.IO.Path.Combine(CS.UnityEngine.Application.persistentDataPath, "pixelz_festive.json")
        if CS.System.IO.File.Exists(p) then
            PF.file = JSON:decode(CS.System.IO.File.ReadAllText(p))
            log("festive calendar loaded from " .. p)
        end
    end)
    if not ok then log("festive file error: " .. tostring(err)) end
end

-- run fn with a temporary server time (dt) and/or christmas switch (flag); always restore.
-- The switch is login `open_christmas_status`, stored in MyGameGolbal static +0x90, which Il2CppDumper names
-- guild_wing_open_status (docs/api_db/notes_time_mechanics.md).
local function with_clock(dt, flag, fn)
    local real_t, real_f = G.gb_server_time, G.guild_wing_open_status
    if dt ~= nil then G.gb_server_time = dt end
    if flag ~= nil then G.guild_wing_open_status = flag end
    local ok, err = pcall(fn)
    G.gb_server_time = real_t
    G.guild_wing_open_status = real_f
    if not ok then log("error in festive call: " .. tostring(err)) end
end

local function halloween_after(self, from_notice)
    if not PF.active("halloween") then return end
    local so = G.sysObj
    if from_notice then
        -- original: graveyard open every day while it is Halloween (only for base city type 1)
        if so ~= nil and self.base_City_Type:GetHashCode() == 1 then
            so.curMuDiInWSJ = true
            so.curMuDiOpen = true
        end
    else
        if G.guild_operate_open_status then
            if so ~= nil then so.curMuDiInWSJ = true end
            if self.wan_sheng_jie_show ~= nil then self.wan_sheng_jie_show:SetActive(true) end
        end
    end
end

function PF.install()
    if PF.installed then return end
    load_file()
    for _, cls in ipairs({ Hero.MainGame_1, Hero.Map_998_Jie_Ri_Load, Hero.V_Gameing_UI_MAP, Hero.Map_99X_Load }) do
        xlua.private_accessible(cls)
    end

    util.hotfix_ex(Hero.MainGame_1, "loginToServerSuccCallBack", function(self, res)
        pcall(function()
            if res ~= nil and res:ContainsKey("festive_calendar") then
                PF.server = JSON:decode(res:get_Item("festive_calendar"):ToJson())
                log("festive calendar from server")
            end
        end)
        for _, fn in ipairs(PixelzLoginListeners) do
            local ok, err = pcall(fn, res)
            if not ok then log("login listener error: " .. tostring(err)) end
        end
        self:loginToServerSuccCallBack(res)
    end)

    util.hotfix_ex(Hero.Map_998_Jie_Ri_Load, "Start", function(self)
        local dt, flag = nil, nil
        if PF.active("christmas") then dt = DateTime(2020, 12, 25, 12, 0, 0)
        elseif PF.active("newyear") then dt = DateTime(2020, 12, 30, 12, 0, 0)
        elseif PF.active("decor") then dt = DateTime(2020, 10, 1, 12, 0, 0)
        else flag = false end
        log("shelter decorations: " .. PF.state())
        with_clock(dt, flag, function() self:Start() end)
    end)

    util.hotfix_ex(Hero.V_Gameing_UI_MAP, "updateBigMapReward", function(self)
        local dt = nil
        if PF.active("christmas") then dt = DateTime(2019, 12, 25, 12, 0, 0)
        elseif PF.active("newyear") then dt = DateTime(2019, 12, 30, 12, 0, 0) end
        with_clock(dt, nil, function() self:updateBigMapReward() end)
    end)

    util.hotfix_ex(Hero.Map_99X_Load, "Start", function(self)
        self:Start()
        pcall(halloween_after, self, false)
    end)

    util.hotfix_ex(Hero.Map_99X_Load, "getNoticeTimeSucc", function(self, data)
        self:getNoticeTimeSucc(data)
        pcall(halloween_after, self, true)
    end)

    PF.installed = true
    log("festive hotfix v" .. PF.version .. " installed")
end

PixelzModules = PixelzModules or {}
table.insert(PixelzModules, PF)

return PF
