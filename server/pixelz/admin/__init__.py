"""Administrator web UI mounted at /admin (server-rendered Jinja2, HTTP Basic auth, CSRF-protected POST actions,
every action written to the admin_audit table).

Pages: dashboard, request journal (+ needs attention), players (account, sessions, profile, cloud saves, marks, oplog,
ranks, friends, mail, payments), mail & gifts, web grants, orders, gift codes, festival/lottery schedule, festive
calendar & seasons, leaderboards, login news, item catalog, settings, hot update, DB browser (+ SQL console), log files.
"""
from . import base
from . import p_dash, p_journal, p_players, p_gifts, p_codes, p_events, p_ranks, p_settings, p_db  # noqa: F401

base.router.include_router(base.pages)
router = base.router

__all__ = ["router"]
