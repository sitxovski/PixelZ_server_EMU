"""Game API gateway: POST /<method> with the encrypted body (docs/protocol.md).

Pipeline: decrypt -> signature check -> handler lookup -> maintenance / auth (token, ban, superseded session)
-> handler -> {"code":0,"data":{...,"time"}} -> encrypt with a random key (index in response header herot5).
Every call is journaled (reqlog) with its category.
"""
import random
import re
import time
import traceback

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from . import crypto, db, reqlog, settings
from .registry import COMMON_PARAMS, HANDLERS, ApiError, Ctx

METHOD_RE = re.compile(r"^[a-z]+\.[A-Za-z0-9_]+$")
MAX_BODY = 64 * 1024 * 1024       # encrypted API body cap (cloud saves are far smaller)
NO_MAINTENANCE = {"game.getVersion", "account.login", "game.getServerTime", "game.getNewsPublic"}


def _encode(payload: dict, now: int):
    k = random.randrange(10)
    body = crypto.encrypt(db.jdump(payload), k)
    return body, {"herot5": crypto.make_herot5(k), "herots": str(now),
                  "Content-Control": "no-store, no-cache, must-revalidate"}


def _auth(ctx: Ctx):
    token = ctx.params.get("token", "")
    ctx.token = token
    s = db.q1("SELECT s.*, u.banned FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?", (token,))
    if s is None:
        raise ApiError(-994, "session expired")          # client: 登陆已过期 (login expired)
    if not s["active"]:
        raise ApiError(-996, "logged in elsewhere")      # client: 已在其它设备上登陆
    if s["banned"]:
        raise ApiError(-995, "banned")                   # client: 您的账号已被限制登录
    ctx.user = db.q1("SELECT * FROM users WHERE id=?", (s["user_id"],))
    db.x("UPDATE sessions SET last_seen=? WHERE token=?", (ctx.now, token))
    db.x("UPDATE users SET last_seen=? WHERE id=?", (ctx.now, ctx.user["id"]))


def process(method: str, body: str, headers: dict, ip: str):
    """Returns (http_status, body_text, response_headers, log_entry)."""
    t0 = time.time()
    now = settings.now()
    log = {"method": method, "http_method": "POST", "path": "/" + method, "ip": ip,
           "req_headers": headers, "req_body": body[:20000], "category": "ok"}
    h5, ts, sig = headers.get("herot5", ""), headers.get("herots", ""), headers.get("herot1", "")
    # ---- decrypt
    try:
        plain = crypto.decrypt(body, crypto.key_from_herot5(h5)) if body else ""
        params = crypto.parse_params(plain)
    except Exception as e:  # noqa: BLE001
        log.update(category="decode_error", error=repr(e), http_status=400)
        return 400, "", {}, log
    log.update(req_plain=plain, params={k: v for k, v in params.items()})
    # ---- signature
    if sig != crypto.sign(ts, body):
        log["category"] = "bad_signature"
        log["note"] = "expected %s" % crypto.sign(ts, body)
        if settings.get("strict_signature"):
            log["http_status"] = 404
            return 404, "", {}, log
    ctx = Ctx(method=method, params=params, now=now, lang=headers.get("hero-lang", "en"), ip=ip, headers=headers)
    h = HANDLERS.get(method)
    payload = None
    try:
        if h is None:
            log["category"] = "unknown_method"
            payload = {"code": 0, "data": {"time": now}}
        else:
            if settings.get("maintenance") and method not in NO_MAINTENANCE:
                raise ApiError(-899, "server closed")
            if h.auth:
                _auth(ctx)
            data = h.fn(ctx)
            if data is None:
                data = {}
            data.setdefault("time", now)
            payload = {"code": 0, "data": data}
            extra = set(params) - set(h.params) - COMMON_PARAMS
            if extra and log["category"] == "ok":
                log["category"] = "unknown_params"
                log["note"] = "unexpected keys: " + ",".join(sorted(extra))
    except ApiError as e:
        payload = {"code": e.code, "msg": e.msg}
        if log["category"] == "ok":
            log["category"] = "bad_token" if e.code in (-994, -996, -995) else "api_error"
    except Exception as e:  # noqa: BLE001
        log["category"] = "error"
        log["error"] = "".join(traceback.format_exception(type(e), e, e.__traceback__))[-8000:]
        payload = {"code": -1, "msg": "server error"}
    log["user_id"] = ctx.uid or None
    if ctx.extra:
        log["note"] = ((log.get("note") or "") + " " + db.jdump(ctx.extra)).strip()
    text, rh = _encode(payload, now)
    log.update(resp_json=db.jdump(payload)[:200000], resp_code=payload.get("code"), http_status=200,
               duration_ms=round((time.time() - t0) * 1000, 2))
    return 200, text, rh, log


async def _read_body(request: Request, limit: int):
    """Request body, or None when it exceeds `limit` bytes (the server listens on 0.0.0.0: no unbounded reads)."""
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            return None
    return bytes(buf)


async def api_endpoint(request: Request):
    method = request.path_params["method"]
    headers = {k.lower(): v for k, v in request.headers.items()}
    ip = request.client.host if request.client else ""
    raw = await _read_body(request, MAX_BODY)
    if raw is None:
        log = {"method": method, "http_method": "POST", "path": "/" + method, "ip": ip, "req_headers": headers,
               "category": "decode_error", "http_status": 413, "error": "body larger than %d bytes" % MAX_BODY}
        await run_in_threadpool(reqlog.record, log)
        return Response(status_code=413)
    body = raw.decode("utf-8", "replace").strip()

    def run():
        status, text, rh, log = process(method, body, headers, ip)
        try:
            reqlog.record(log)
        except Exception:  # noqa: BLE001 — logging must never break the game
            traceback.print_exc()
        return status, text, rh

    status, text, rh = await run_in_threadpool(run)
    return PlainTextResponse(text, status_code=status, headers=rh, media_type="text/plain; charset=utf-8")


async def non_api_endpoint(request: Request):
    raw = await _read_body(request, 1024 * 1024)          # only 20000 chars are journaled anyway
    body = raw.decode("utf-8", "replace") if raw is not None else "<body over 1 MiB, not read>"
    entry = {"method": None, "http_method": request.method, "path": str(request.url.path) +
             ("?" + request.url.query if request.url.query else ""),
             "ip": request.client.host if request.client else "", "category": "non_api", "http_status": 404,
             "req_headers": {k.lower(): v for k, v in request.headers.items()}, "req_body": body[:20000]}
    await run_in_threadpool(reqlog.record, entry)
    return Response(status_code=404)


def is_api_path(path: str) -> bool:
    return bool(METHOD_RE.match(path.strip("/")))
