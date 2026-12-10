## user.getFriendList
- Client: `MyHttpUtil$$getFriendList` (0x1B8E6FC) `(Action<JsonData> cb, bool random, int rankCount)`. Response lambda `<>c__DisplayClass57_0$$<getFriendList>b__0` (0x1B970A8) only hides the loading animation and passes the whole `data` object to `cb`. Error lambda `b__57_1` shows "通信失败,请确保网络通畅" (network error).
- Request: `random=<bool.ToString()>` (`True`/`False`), `rankCount=<int>`. There are two callers:
  | caller | random | rankCount | callback |
  |---|---|---|---|
  | `V_Friend_Sys_UI$$showList` tab 1 (0x2AB180C) | `False` | `50` | `V_Friend_Sys_UI$$getFriendListSucc` |
  | `V_Gameing_UI_MAP$$openOtherPlayerList`, friends tab (0x2C2C384) | `True` | `6` | `V_Gameing_UI_MAP$$getFriendListSucc` |
- Response: `data.list` is a required array. If the key is missing, `JsonData.get_Item` throws. Each element goes through `JsonMapper.ToObject<FriendPlayer>(elem.ToJson())`, which is strict, and LitJson's `skip_non_members=true` drops unknown keys (`JsonReader..ctor` 0x36BE0A8 stores 1 at +0x41).
- `FriendPlayer` fields. Every one must be a JSON **string** (or null). A JSON number throws in the mapper.
  | field | client use (evidence) |
  |---|---|
  | `userid` | `UI_FriendItem.player_id`. Sent back as `userid` in the accept, refuse and like calls. |
  | `displayName` | Name label. `""` or `"NULL"` is replaced with `LangUtil.getStr("神秘组织")` (`UI_FriendItem$$updateInfo` 0x2B2F4F0). |
  | `level` | Friends screen shows "等级: "+level. The map list runs `Int32.Parse(level)` (`UI_OtherPlayerItem$$init` 0x2B4216C), so it **must be a decimal string**. |
  | `lastLoginTime` | Optional. If non-null and not `""`, it goes through `Int32.Parse` and then `ClacUtil.intToTime` (a unix timestamp in seconds, `UI_FriendItem$$init` 0x2B2F1B8). If it is 3 days or more in the past, the friends tab shows "超过{0}天未上线". |
  | `flag` | **Must not be null**: `updateInfo` dereferences it (`cbz x20` leads to an NRE at 0x2B2F7BC). The format is the same as rank `nameFlag`: comma-separated, element 0 `"1"` = highlighted name colour, the other elements are title keys looked up as GDE `title_<x>`. `flag == "1"` alone gives the colour only. Use `""` for none. |
- UI (friends screen): plays a sound, creates one `UI_FriendItem` per element, and on tab 1 calls `SaveUtil.saveFriendInfo` (local `My_Friend_info` = userids joined with `|`). It sets the label "好友数量:{count}/50". The client assumes a cap of 50 friends.
- Server must persist: the friend graph (mutual edges) and each player's public `displayName`, `level`, last-login time and name flag. Apply `rankCount` as a limit. `random=True` should return a random sample of friends (guess).
- Minimal safe response: `{"list":[]}` (this was captured live: `captures/live_probe/11_user.getFriendList.json`).

## user.getFriendRequestList
- Client: `MyHttpUtil$$getRequestFriendList` (0x1B8EA4C) `(cb, int rankCount)`. Lambda `<>c__DisplayClass58_0$$<getRequestFriendList>b__0` (0x1B97254) forwards `data`. The error lambda shows the network-error text.
- Request: `rankCount=50` from both callers.
- Callers and use of the response:
  - `V_Friend_Sys_UI$$showList` tab 2 uses the same `getFriendListSucc`, so `data.list[]` = `FriendPlayer` with the same strict string types. Items show Agree/Refuse buttons (`listType` 2).
  - `Map_99X_Load$$Start` (call at 0x2A6230C, on every base-map load) calls `Map_99X_Load$$getFriendListSucc` (0x2A62550). If `list.Count >= 1` it calls `V_Gameing_UI_Root_3.openFriendNewIcon` (friend red dot). Only the count is read here.
- `list` holds pending incoming requests: the senders of `user.sendFriendRequest` to this user. `flag` must be a non-null string here as well.
- Server must persist: pending requests (from → to) until they are accepted or refused.
- Minimal safe response: `{"list":[]}` (captured live, `13_user.getFriendRequestList.json`).

## user.sendFriendRequest
- Client: `MyHttpUtil$$addFriend` (0x1B8DA2C) `(string userid)`. Request: `userid=<target user id>`.
- Caller `V_Gameing_UI_Root_3$$baseCityInfoAddFriendBtnClick` (0x2C110BC):
  - Requires a local ObscuredBool flag. When it is false the client shows "抵达避难所后可以申请好友" (you can request friends after reaching the shelter) and sends nothing.
  - Reads `userid` from the viewed player's JsonData (`ContainsKey("userid")` then `ToString()`). That is the profile of the player shown in base-city info, probably from `game.getOtherPlayerData` (guess).
  - Shows "申请成功,请等待对方同意" (request sent) **before** the request is sent.
- Response lambda `<>c$$<addFriend>b__52_0` (0x1B93F0C): if `data` contains `ok` and `ok.ToString() == "False"`, it shows "对方好友已满，无法申请" (the target's friend list is full). Any other content is ignored, and errors are ignored (`b__52_1` is empty).
  - JSON `false` prints as `"False"` in LitJson, so send a JSON bool. The string `"false"` would **not** match.
- Server: if the target already has 50 friends, return `{"ok":false}`. Otherwise store the pending request and return `{"ok":true}`. Duplicate requests and already-friends cases are not handled by the client, so returning ok:true for them is harmless.
- Minimal safe response: `{"ok":true}`.

## user.acceptFriendRequest
- Client: `MyHttpUtil$$agreeFriend` (0x1B8DF4C) `(string userid)`. Request: `userid=<requester id>` (`UI_FriendItem.player_id`).
- Caller `UI_FriendItem$$agreeBtnClick` (0x2B303B0) is optimistic: it shows "成功加为好友" (friend added), hides the item and resets the scroll view.
- The response lambda `<>c$$<agreeFriend>b__54_0` (0x1B9401C) is an empty `ret`, and the error lambda `b__54_1` is also empty. The response is never read.
- Server must persist: delete the pending request and create a mutual friendship. Respect the 50 cap if desired; the client cannot show a failure.
- Minimal safe response: `{"ok":true}`. Any `code:0` body works.

## user.refuseFriendRequest
- Client: `MyHttpUtil$$cancelFriend` (0x1B8DCBC) `(string userid)`. Request: `userid=<requester id>`.
- Caller `UI_FriendItem$$cancelBtnClick` (0x2B30218) is optimistic: it shows "已拒绝" (refused) and hides the item.
- The response lambda `b__53_0` (0x1B94014) and error lambda `b__53_1` are both empty. Nothing is read.
- Server must persist: delete the pending request (requester → me).
- Minimal safe response: `{"ok":true}`.

## user.deleteFriend
- Client: `MyHttpUtil$$delFriend` (0x1B8E1DC) `(string userid)`. Request: `userid=<friend id>`.
- Caller `V_Gameing_UI_Root_3$$baseCityInfoDelFriendBtnClick` (0x2C10EE8) reads `userid` from the viewed player's JsonData. It then, without waiting for the reply:
  1. sends the request;
  2. calls `closeMyBaseCityInfo`;
  3. shows "删除成功" (deleted);
  4. calls `V_Friend_Sys_UI.friendTab1Click`, which immediately sends `user.getFriendList` again.
- The response lambda `b__55_0` and error lambda `b__55_1` are empty.
- Server must persist: remove both directions of the friendship. The refresh `getFriendList` can arrive straight after, so apply the delete synchronously before replying.
- Minimal safe response: `{"ok":true}`.

## user.likeFriend
- Client: `MyHttpUtil$$giftToFriend` (0x1B8E46C) `(string userid)`. Request: `userid=<friend id>`. This is the "gift to friend" button.
- Caller `UI_FriendItem$$giftBtnClick` (0x2B30548) does everything locally:
  - Daily limit: the local list `SysObj+0x468` count `>= 31` gives "每天可赠送{0}位好友" ("30").
  - If `SysObj.isGift(userid)` is already true, it does nothing.
  - Otherwise it gives the **sender** `CollectObj("other3", 50)` via `pickItem`, sends the request, adds the userid to the local list, calls `SaveUtil.saveFriendGift`, and shows "赠送成功" (gift sent).
  - The local list is cleared daily in `Map_99X_Load$$getNoticeTimeSucc` (`SaveUtil.clearFriendGift`).
- The response lambda `b__56_0` (0x1B9402C) and error lambda are empty.
- The recipient side goes through `user.getNotice`, handled in `Map_99X_Load$$getNoticeTimeSucc` (0x2A62650):
  - `data.friendLike` is an array of `FriendPlayer`, and the same strict string types apply. Only `displayName` is used.
  - For each entry, up to the remaining local daily quota (`SaveUtil.LoadFriendMailCount`), the client builds a **local** mail: `MailInfoData(localKey, "{0}的赠送", "来自远方幸存者{0}的祝福。")` with randomly chosen item rewards, then calls `SaveUtil.saveOneMail` and `saveFriendMailCount`.
  - The reward is generated client-side. The server only says who liked you.
- Server must persist: pending likes per recipient (sender id/name). Return them in the recipient's next `user.getNotice.friendLike` and then clear them. Clearing is a guess; otherwise the gifts would repeat every login.
- Minimal safe response: `{"ok":true}`, and `getNotice.friendLike: []`.

## user.claimMail
- **Where the mail list comes from:** `user.getNews`.
  - `V_Gameing_UI_Root_3$$openMailReady` (0x2C18A2C) calls `MyHttpUtil$$getTitleNews` (0x1B85CC4) with request `lang=<enum name>`.
  - The lambda `<getTitleNews>b__0` (0x1B982D4) passes `data["news"]` to `V_Gameing_UI_Root_3$$openMail` (0x2C18B00). `news` is required: a missing key throws.
- Each `news[i]` is processed like this:
  - It goes through `ToObject<MailInfoData>(elem.ToJson())`. Strict types, unknown keys ignored:
    | key | JSON type | meaning |
    |---|---|---|
    | `id` | **int** | Server mail id, must be `>= 0`. Negative ids mean local mail. |
    | `title` | string | Title. |
    | `content` | string | Body. |
    | `claimed` | **bool** | Claimed mails are appended to the end, unclaimed ones inserted at index 0. A claimed mail shows the "already received" tip and hides the claim button (`openMailInfo` 0x2C19930). |
    | `reOrder` | string or null | If not `""`/null, it is a GDE `ChargeRoot` key (e.g. `charge_16`): a re-delivered purchase. `openMailInfo` shows that root's `reward_1..3` (where `"0"` = empty) instead of `rewards`. |
  - Then `elem["rewards"]` is read separately. It is **required** (use `[]`, never null or missing). Each item is `{"name":<item key string>,"count":<int or digit string>}`, read as `ToString()` then `Int32.Parse`, giving `new CollectObj(name, count)` added to `rewardList`.
  - **Do not send a `rewardList` key.** The mapper would try to build `CollectObj` from JSON.
- Local mails (`SaveUtil.loadAllMail`: friend gifts and daily mails) are inserted in front of the server mails.
- Claim: `V_Gameing_UI_Root_3$$uiMailInfoGetBtnClick` (0x2C19338).
  - If `id < 0`, the mail is local: the client calls `getMailRewardSucc` + `SaveUtil.delOneMail` and sends no request.
  - Otherwise it calls `MyHttpUtil$$getMailReward` (0x1B860D4), which sends `user.claimMail` with request `keys=mailId`, `mailId=<id as int string>`.
- Response: the lambda `<getMailReward>b__0` (0x1B94500) hides the loading animation and invokes a plain `Action`. **The body is never read.**
  - Any `code:0` leads to `getMailRewardSucc` (0x2C19568). That function grants the rewards from the getNews data: it calls `chargeSuccess(GDEChargeRoot[reOrder])` if `reOrder` is set, otherwise `pickItem` for each `rewardList` entry (rarity 7 items are logged through `user.operationlog` "邮件领取红色品质_…"). It then sets `claimed=true` and shows "领取成功" (claimed).
  - With `code != 0` the promise rejects and nothing is granted.
- "Claim all" (`oneKeyGetMailBtnClick` 0x2C18654) only iterates `SaveUtil.loadAllMail()` (local mails). Server mails must be claimed one by one.
- Server must persist: per-user mail with id, title/content per language, rewards and claimed flag. `claimMail` must set `claimed=true` so the next `getNews` does not offer the mail again. Reject unknown or already-claimed ids with a non-zero `code` to prevent double claims.
- Minimal safe responses: `user.getNews` → `{"news":[]}` (captured), `user.claimMail` → `{"ok":true}`.

## user.pay
- Client: `MyHttpUtil$$saveChargeOrder(string order_id, string status, GDEChargeRootData root)` (0x1B8D040). Request (built at 0x1B8D1C8–0x1B8D3D8):
  | param | value |
  |---|---|
  | `orderNo` | `order_id`. 32-char hex MD5 from `Util.CreateMD5(concat(..., "_", ..., "_", Util.getTimeStamp(), "_", Build_Set.channel))` in `chargeBtnClick`. The exact first fields (device type / user id) are a guess. Example `226AD622FFDE01FF956F4F5F86C738E0`. |
  | `productId` | `root.ios_id` if device type == 1, else `root.android_id` (store SKU). |
  | `amount` | `Build_Set.is_china_version ? root.price_cn.ToString() : root.price_en` |
  | `status` | `"0"` when the order is created (`V_Gameing_UI_Root$$chargeBtnClick` 0x2BA1E04), `"2"` once the client has confirmed and delivered it (`getChargeOverSucc` 0x2BA3E68, `getCheckChargeOverSucc` 0x2BA2A90). No other values are sent. |
  | `gold` | `root.reward_count_1` |
  | `channel` | `Build_Set.channel` |
  | `platform` | `Device_Type` enum name (`android`) |
  | `root_key` | GDE ChargeRoot key, e.g. `charge_16` |
- Response: success and error lambdas `<>c$$<saveChargeOrder>b__48_0/1` (0x1B93DE4/0x1B93DE8) are both empty `ret`, so **nothing is read**.
- Context (`chargeBtnClick` 0x2BA115C):
  - `!Build_Set.is_open_charge` gives "暂未开启" (not available yet).
  - `Build_Set.is_qa_test_version` calls `chargeSuccess(root)` directly with no server or SDK involved.
  - Otherwise the client saves the order locally (`SaveUtil.saveChargeOrder` → `all_my_order_id` = `orderNo|rootKey,...`), sends `user.pay` status 0, stores the pending order in `V_Gameing_UI_Root+0x1B10/0x1B18`, and calls `JoyBoxSdk.pay(extInfo, "PayCallBack")`.
  - The SDK notify URL is `<http_server>game.paid?channel=<channel>`, a server-to-server callback endpoint `game.paid` (not called by the client).
- Server must persist: the order (orderNo, user, rootkey, productId, amount, status 0 → 2).
- Minimal safe response: `{"ok":true}`.

## user.pullChargeResult
- Client: `MyHttpUtil$$getChargeOver(cb, string orderId)` (0x1B894A4). Request: `orderNo=<orderNo>`.
  - The lambda `<getChargeOver>b__0` (0x1B95198) forwards `data`.
  - The error lambda `b__28_1` (0x1B9365C) shows "通信失败,请确保网络通畅" (network error) **on every failed poll**.
- Polling:
  - `SDK_CallBack$$PayCallBack` (0x2C50F94): if the SDK result has no `error` key, it sets the poll counter `+0x1B24 = 30`.
  - `V_Gameing_UI_Root$$Update` calls `checkChargeOver` (0x2B69C3C) every 1.0 s while counter > 0 and a pending order exists. That is at most 30 polls, with callback `getChargeOverSucc`.
- `getChargeOverSucc` (0x2BA3CC8):
  - It runs `Boolean.Parse(data["ok"].ToString())`, so `ok` is **required** (JSON bool, or the string "true"/"false").
  - `ok:true`: sends `user.pay` status 2, calls `chargeSuccess(root)` (the rewards are granted from GDE on the client), `SaveUtil.removeChargeOrder`, `chargeCountAdd` → `savePointForLeiTing("Purchase"` or `"Purchase twice")`, and `updateAllPlayerData` (cloud save).
  - `ok:false`: logs "充值失败" (charge failed). If the pending orderNo were `""` it would take the success path (client quirk).
  - In both cases the pending order is cleared and polling **stops**. Only a `code != 0` error keeps polling, with an error toast each time.
- Manual re-check:
  - `chargeReCheckOrderBtnClick` (0x2BA2384) loads `all_my_order_id` and calls `startCheckChargeOrder` for each order.
  - The callback is `getCheckChargeOverSucc` (0x2BA28CC). If `ok:true` and the order is known, it sends `user.pay` status 2 and calls `chargeSuccess`.
  - Then `removeCheckChargeOrder` deletes the local order **regardless of ok**.
- Server must persist: payment confirmation per orderNo (set by `game.paid`). Return ok:true only once per order to avoid double delivery (guess about what the original server did).
- Minimal safe response: `{"ok":false}`. No real payments are possible offline. Note that `{"ok":true}` would make the "re-check order" button grant any locally created order for free.

## user.updateOrder
- Client: `MyHttpUtil$$reCheckOrderToServer(Action cb)` (0x1B89A58). Request: built from `V_Gameing_UI_Root.recheckOrderList` (`List<ChargeReCheckOrder>`):
  - `success=<orderno,orderno,...>` holds orders with `status == 2`.
  - `fail=<orderno,...>` holds all other orders.
  - Both are comma-joined and may be empty strings.
- Response: the lambda `<reCheckOrderToServer>b__0` (0x1B95494) hides the loading animation and invokes `cb` (`reCheckOrderToServerSucc`, 0x2BA3258). **The body is not read.** The error lambda shows the network-error text.
- `reCheckOrderToServerSucc`: for each list entry with `status == 2` it calls `chargeSuccess(GDEChargeRoot[rootkey])` and shows "补单成功!" (re-delivery succeeded). The delivery decision comes from the `status` the server returned in `getUnbilledOrderList`.
- Reachability: `checkReCheckOrder` (0x2BA20FC, the only caller) has **no native callers** (0 xrefs). It is only reachable from xLua hotfix code, and no Lua was found in the APK. This method is probably dead in v1.070 (guess).
- Server must persist: mark the `success` orders as delivered (billed) and the `fail` orders as cancelled, so they leave the unbilled list.
- Minimal safe response: `{"ok":true}`.

## user.getUnbilledOrderList
- Client: `MyHttpUtil$$getAllChargeOrder(cb)` (0x1B8976C).
  - Request: `timerange=<SaveUtil.getReOrderByHandKey()>`, i.e. the local value `re_order_by_hand_key` (a string; its meaning is unknown, possibly a time window in seconds). The live probe used `2592000` (30 days). That value was ours, not the client's.
  - The lambda `<getAllChargeOrder>b__0` (0x1B952E4) forwards `data`.
- Callback `V_Gameing_UI_Root$$getAllChargeOrderSucc` (0x2BA3588):
  - Stores `data["list"]` (required) and logs the count.
  - Count 0 shows "您无任何充值失败记录" (no failed charges).
  - Otherwise it shows loading and arms `checkReCheckOrder`. That function maps each element with `ToObject<ChargeReCheckOrder>`, which is strict: `orderno` string, `rootkey` string, `status` **int** (optional, default 0). It inserts the orders into `recheckOrderList`, then calls `user.updateOrder`.
- Meaning of `status`: only orders with `status: 2` are delivered by the client (`chargeSuccess(rootkey)`). Other values are reported back as `fail`.
  - The live response for this account was `{"list":[{"orderno":"226AD622…","rootkey":"charge_16"}]}` (no status), which would be treated as fail.
- Reachability: `getAllChargeOrder` and `getAllChargeOrderSucc` have no native callers, only xLua wrappers. Same Lua-only/dead status as `user.updateOrder`.
- Minimal safe response: `{"list":[]}`.

## user.pullWebChargeResult
- Client: `MyHttpUtil$$foreachGetChargeByWeb(cb)` (0x1B89ED8). The request has no params (only `token`). The lambda `<foreachGetChargeByWeb>b__0` (0x1B95630) forwards `data`. The error lambda is empty, so errors fail silently.
- Polling: `V_Charge_By_Web$$Update` (0x2A95164) calls this **every 45 s** (timer reset to 45.0f) when both conditions hold:
  - a player ObscuredInt (likely level; guess) is `>= 6`;
  - that value is `< 11`, or the current map id is 999 or 998.
  - The callback is `webChargeSuccess`.
- `V_Charge_By_Web$$webChargeSuccess` (0x2A95374) reads `data["list"]` (required). Each element is `ToObject<ChargeResultByWeb>`, which is strict: `rootkey` string, `orderno` string, `point` **string**.
  - `rootkey == "card"` (web point card): `Int32.Parse(point)`, then `pickItem(CollectObj("other2", point))` and `user.operationlog key=gold value="+<point>_<cur>_WEB点卡充值"`.
  - Any other `rootkey`: `chargeSuccess(GDEChargeRoot[rootkey])`. `point` is unused, but it must still be a string or null.
  - The client joins the `orderno`s with `,`. If `list.Count >= 1` it calls `user.confirmWebChargeResult`.
- Server must persist: web-shop orders per user (orderno, rootkey or card points, delivered flag). Only return orders that have not been confirmed yet. Returning the same order again re-grants it every 45 s.
- Minimal safe response: `{"list":[]}` (captured live, `18_user.pullWebChargeResult.json`).

## user.confirmWebChargeResult
- Client: `MyHttpUtil$$chargeByWebSucc(string succStr)` (0x1B8A0DC). Request: `success=<orderno,orderno,...>`, built in `webChargeSuccess` after the client has delivered those orders.
- Response: the lambdas `<>c$$<chargeByWebSucc>b__32_0/1` (0x1B939AC/0x1B939B0) are empty. Nothing is read, and errors are silent. The static scan listed `list` as a response key; that `list` actually comes from the preceding pullWebChargeResult data.
- Server must persist: mark the listed ordernos as delivered so `pullWebChargeResult` stops returning them. The client has already granted the items before this call, so a lost confirm means a duplicate grant 45 s later. Make the operation idempotent.
- Minimal safe response: `{"ok":true}`.
