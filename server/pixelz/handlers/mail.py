"""Mail (user.getNews / user.claimMail) and the daily notice tick (user.getNotice).

Spec: docs/api_db/notes/user_social_charge.md (claimMail, mail list), user_core.md (getNews, getNotice).
MailInfoData (strict): id:int>=0, title:string, content:string, claimed:bool, reOrder:string;
rewards[] = {name:<GDE item key>, count:int}. Rewards are granted client-side on any code 0 -> the server must
reject repeat claims (code != 0).
"""
from .. import db
from ..registry import ApiError, api

# other modules (guild) append fn(ctx) -> dict to add keys to user.getNotice (e.g. boss / boss_search red dots)
NOTICE_EXTRA = []

db.register_schema("""
CREATE TABLE IF NOT EXISTS mails (
  id INTEGER PRIMARY KEY, user_id INTEGER,          -- NULL = broadcast to everybody
  title TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '',
  i18n TEXT,                                         -- {"ru": {"title":..,"content":..}, ...}
  rewards TEXT NOT NULL DEFAULT '[]', re_order TEXT NOT NULL DEFAULT '',
  start INTEGER, end INTEGER, created INTEGER, deleted INTEGER NOT NULL DEFAULT 0, note TEXT
);
CREATE INDEX IF NOT EXISTS mails_user ON mails(user_id);
CREATE TABLE IF NOT EXISTS mail_claims (
  mail_id INTEGER NOT NULL, user_id INTEGER NOT NULL, ts INTEGER, PRIMARY KEY (mail_id, user_id)
);
""")


def visible_mails(uid: int, now: int, created: int):
    return db.q("SELECT m.*, c.ts AS claimed_ts FROM mails m LEFT JOIN mail_claims c ON c.mail_id=m.id AND c.user_id=? "
                "WHERE m.deleted=0 AND (m.user_id=? OR m.user_id IS NULL) "
                "AND (m.start IS NULL OR m.start<=?) AND (m.end IS NULL OR m.end>?) ORDER BY m.id DESC",
                (uid, uid, now, now))


def mail_json(m, lang: str):
    title, content = m["title"], m["content"]
    tr = db.jload(m["i18n"], {}) or {}
    if lang in tr:
        title = tr[lang].get("title", title)
        content = tr[lang].get("content", content)
    return {"id": int(m["id"]), "title": title or "", "content": content or "", "claimed": m["claimed_ts"] is not None,
            "reOrder": m["re_order"] or "",
            "rewards": [{"name": str(r["name"]), "count": int(r["count"])} for r in db.jload(m["rewards"], [])]}


@api("user.getNews", params=["lang"])
def get_news(ctx):
    """Mailbox: news[] (MailInfoData + rewards). Claimed mails are kept for 30 days."""
    rows = visible_mails(ctx.uid, ctx.now, ctx.user["created"])
    out = [mail_json(m, ctx.p("lang", ctx.lang)) for m in rows
           if m["claimed_ts"] is None or ctx.now - m["claimed_ts"] < 30 * 86400]
    return {"news": out}


@api("user.claimMail", params=["mailId"])
def claim_mail(ctx):
    """Mark claimed; unknown/foreign/already-claimed -> error code (client then grants nothing)."""
    mid = ctx.p_int("mailId", -1)
    with db.tx():
        m = db.q1("SELECT * FROM mails WHERE id=? AND deleted=0 AND (user_id=? OR user_id IS NULL) "
                  "AND (start IS NULL OR start<=?) AND (end IS NULL OR end>?)", (mid, ctx.uid, ctx.now, ctx.now))
        if m is None:
            raise ApiError(-10002, "no such mail")
        if db.q1("SELECT 1 FROM mail_claims WHERE mail_id=? AND user_id=?", (mid, ctx.uid)):
            raise ApiError(-10003, "already claimed")
        db.x("INSERT INTO mail_claims(mail_id,user_id,ts) VALUES(?,?,?)", (mid, ctx.uid, ctx.now))
    ctx.extra["rewards"] = db.jload(m["rewards"], [])
    return {"ok": True}


@api("user.getNotice")
def get_notice(ctx):
    """Daily tick: time (server clock), mail (1 = unclaimed mail), friendLike[] (FriendPlayer, delivered once)."""
    from .social import friend_player
    rows = visible_mails(ctx.uid, ctx.now, ctx.user["created"])
    unclaimed = any(m["claimed_ts"] is None for m in rows)
    with db.tx():
        gifts = db.q("SELECT * FROM friend_gifts WHERE to_id=? AND delivered=0 ORDER BY id", (ctx.uid,))
        if gifts:
            db.x("UPDATE friend_gifts SET delivered=1 WHERE to_id=? AND delivered=0", (ctx.uid,))
    data = {"mail": 1 if unclaimed else 0, "friendLike": [friend_player(g["from_id"]) for g in gifts],
            "boss": 0, "boss_search": 0}
    for fn in NOTICE_EXTRA:
        data.update(fn(ctx) or {})
    return data
