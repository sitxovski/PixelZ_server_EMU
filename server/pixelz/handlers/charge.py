"""Payments without a payment provider. Spec: docs/api_db/notes/user_social_charge.md (pay … confirmWebChargeResult).

In-game purchase: client creates the order (user.pay status 0), the SDK pay screen fails/cancels offline, the client
polls user.pullChargeResult for 30 s and offers a manual "re-check order" later.
  charge_mode=grant -> every order is approved automatically (free purchases on a private server)
  charge_mode=deny  -> orders wait for an admin approval; the player then presses "re-check order".
ok:true is returned once per order (status approved -> delivering); the client confirms with user.pay status 2.

Web charge (admin gifts): rows in web_grants are delivered by the client's 45-second poll (pullWebChargeResult) and
confirmed by confirmWebChargeResult; rootkey "card" = <point> gold (other2), else a GDE ChargeRoot key.
"""
from .. import db, settings
from ..registry import api

# order status
CREATED, APPROVED, DELIVERING, DELIVERED, DENIED = 0, 1, 4, 2, 3

db.register_schema("""
CREATE TABLE IF NOT EXISTS orders (
  order_no TEXT PRIMARY KEY, user_id INTEGER NOT NULL, root_key TEXT, product_id TEXT, amount TEXT, gold TEXT,
  channel TEXT, platform TEXT, status INTEGER NOT NULL DEFAULT 0, created INTEGER, updated INTEGER, note TEXT
);
CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id, status);
CREATE TABLE IF NOT EXISTS web_grants (
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, order_no TEXT UNIQUE NOT NULL, root_key TEXT NOT NULL,
  point TEXT NOT NULL DEFAULT '0', created INTEGER, delivered INTEGER, note TEXT
);
CREATE INDEX IF NOT EXISTS web_grants_user ON web_grants(user_id, delivered);
""")


@api("user.pay", params=["orderNo", "productId", "amount", "status", "gold", "channel", "platform", "root_key"])
def pay(ctx):
    """Order bookkeeping: status 0 = created by the client, 2 = delivered by the client."""
    no = ctx.p("orderNo")
    if not no:
        return {"ok": False}
    st = ctx.p_int("status", 0)
    with db.tx():
        o = db.q1("SELECT * FROM orders WHERE order_no=?", (no,))
        if o is None:
            status = DELIVERED if st == 2 else CREATED
            if status == CREATED and settings.get("charge_mode") == "grant":
                status = APPROVED
            db.x("INSERT INTO orders(order_no,user_id,root_key,product_id,amount,gold,channel,platform,status,created,updated)"
                 " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                 (no, ctx.uid, ctx.p("root_key"), ctx.p("productId"), ctx.p("amount"), ctx.p("gold"), ctx.p("channel"),
                  ctx.p("platform"), status, ctx.now, ctx.now))
        elif o["user_id"] == ctx.uid and st == 2:
            db.x("UPDATE orders SET status=?, updated=? WHERE order_no=?", (DELIVERED, ctx.now, no))
    return {"ok": True}


@api("user.pullChargeResult", params=["orderNo"])
def pull_charge(ctx):
    """ok:true once per approved order (client grants the GDE charge rewards and sends user.pay status 2)."""
    no = ctx.p("orderNo")
    with db.tx():
        o = db.q1("SELECT * FROM orders WHERE order_no=? AND user_id=?", (no, ctx.uid))
        if o is None:
            return {"ok": False}
        if o["status"] == CREATED and settings.get("charge_mode") == "grant":
            db.x("UPDATE orders SET status=? WHERE order_no=?", (APPROVED, no))
            o = db.q1("SELECT * FROM orders WHERE order_no=?", (no,))
        if o["status"] == APPROVED:
            db.x("UPDATE orders SET status=?, updated=? WHERE order_no=?", (DELIVERING, ctx.now, no))
            return {"ok": True}
    return {"ok": False}


@api("user.getUnbilledOrderList", params=["timerange"])
def unbilled(ctx):
    """ChargeReCheckOrder list (status int; 2 = client delivers). Lua-only path in v1.070, implemented anyway."""
    rows = db.q("SELECT * FROM orders WHERE user_id=? AND status IN (?,?)", (ctx.uid, APPROVED, DELIVERING))
    return {"list": [{"orderno": r["order_no"], "rootkey": r["root_key"] or "", "status": 2} for r in rows]}


@api("user.updateOrder", params=["success", "fail"])
def update_order(ctx):
    ok = [s for s in ctx.p("success").split(",") if s]
    with db.tx():
        for no in ok:
            db.x("UPDATE orders SET status=?, updated=? WHERE order_no=? AND user_id=?", (DELIVERED, ctx.now, no, ctx.uid))
    return {"ok": True}


@api("user.pullWebChargeResult")
def pull_web(ctx):
    """Undelivered admin grants: ChargeResultByWeb {rootkey, orderno, point} — all strings."""
    rows = db.q("SELECT * FROM web_grants WHERE user_id=? AND delivered IS NULL ORDER BY id", (ctx.uid,))
    return {"list": [{"rootkey": r["root_key"], "orderno": r["order_no"], "point": str(r["point"])} for r in rows]}


@api("user.confirmWebChargeResult", params=["success"])
def confirm_web(ctx):
    """Idempotent: mark the listed grants delivered so they are not granted again."""
    with db.tx():
        for no in [s for s in ctx.p("success").split(",") if s]:
            db.x("UPDATE web_grants SET delivered=? WHERE order_no=? AND user_id=? AND delivered IS NULL",
                 (ctx.now, no, ctx.uid))
    return {"ok": True}
