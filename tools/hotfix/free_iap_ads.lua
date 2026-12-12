-- =====================================================================================
-- Pixelz preservation hotfix: in-app purchases and rewarded ads are free and always succeed.
-- (The publisher's payment SDK and the ad SDKs no longer work; without this every purchase/ad fails.)
--
-- Default: ON. Our server can switch either part off with login fields (our extension):
--   data.pixelz_free_iap = false   -> normal purchase flow (JoyBoxSdk.Pay -> user.pullChargeResult on our server)
--   data.pixelz_free_ads = false   -> normal ad flow (LeitingAdPlayer -> SDK)
--
-- IAP  (reverse-engineered, V_Gameing_UI_Root.chargeBtnClick(int idx) @0x2BA115C):
--   the developers' QA path: if Build_Set.is_open_charge and Build_Set.is_qa_test_version are true the client calls
--   chargeSuccess(GDEChargeRoot) immediately — no SDK, no price query, no polling. We enable both flags only for the
--   duration of the click. chargeSuccess grants the GDE ChargeRoot rewards and runs the usual follow-ups
--   (first-charge, holiday/lottery recharge gifts, cloud backup).
-- Ads  (GoogleMobileAdsTool -> ADPlayer/LeitingAdPlayer, ~12 ad buttons):
--   button -> Load -> SDK -> OnBasedVideoLoaded -> AdLoadOver(true) -> Play -> SDK -> OnBasedVideoRewarded +
--   OnBasedVideoClosed -> OnCustomAdGetReward(true). We replace LeitingAdPlayer.Load/Play with the success callbacks,
--   so the SDK is never called (no 15 s timeout, no paused timeScale).
-- =====================================================================================
local FX = { version = 2, iap = true, ads = true, installed = false }
PixelzFree = FX
PixelzLoginListeners = PixelzLoginListeners or {}

local Hero = CS.QianYi.Game.Hero
local function log(msg) CS.UnityEngine.Debug.Log("[pixelz] " .. tostring(msg)) end

local function read_flag(res, key)
    if res ~= nil and res:ContainsKey(key) then
        local v = string.lower(res:get_Item(key):ToString())
        return not (v == "false" or v == "0")
    end
    return nil
end

table.insert(PixelzLoginListeners, function(res)
    local iap, ads = read_flag(res, "pixelz_free_iap"), read_flag(res, "pixelz_free_ads")
    if iap ~= nil then FX.iap = iap end
    if ads ~= nil then FX.ads = ads end
    log(string.format("free iap=%s ads=%s (server)", tostring(FX.iap), tostring(FX.ads)))
end)

function FX.install()
    if FX.installed then return end
    xlua.private_accessible(Hero.V_Gameing_UI_Root)
    xlua.private_accessible(CS.LeitingAdPlayer)
    xlua.private_accessible(CS.ADPlayer)

    util.hotfix_ex(Hero.V_Gameing_UI_Root, "chargeBtnClick", function(self, idx)
        if not FX.iap then return self:chargeBtnClick(idx) end
        local BS = Hero.Build_Set
        local open, qa = BS.is_open_charge, BS.is_qa_test_version
        BS.is_open_charge = true
        BS.is_qa_test_version = true
        local ok, err = pcall(function() self:chargeBtnClick(idx) end)
        BS.is_open_charge = open
        BS.is_qa_test_version = qa
        if ok then log("free purchase: charge_" .. tostring(idx)) else log("free purchase error: " .. tostring(err)) end
    end)

    util.hotfix_ex(CS.LeitingAdPlayer, "Load", function(self, adId, adName, isInit)
        if not FX.ads then return self:Load(adId, adName, isInit) end
        self.canPlayAd = true
        self.canGetReward = false
        -- "already rewarded" latch: set by the delayed callback of OnBasedVideoClosed (@0x20AE204) and cleared only by
        -- the original ADPlayer.Load (@0x20ADB14) we replace; without this only the first ad per launch pays out.
        self.isGetReward = false
        log("free ad loaded: " .. tostring(adName))
        self:OnBasedVideoLoaded()
    end)

    util.hotfix_ex(CS.LeitingAdPlayer, "Play", function(self)
        if not FX.ads then return self:Play() end
        log("free ad watched")
        self:OnBasedVideoRewarded()
        self:OnBasedVideoClosed()
    end)

    FX.installed = true
    log("free iap/ads hotfix v" .. FX.version .. " installed")
end

PixelzModules = PixelzModules or {}
table.insert(PixelzModules, FX)

return FX
