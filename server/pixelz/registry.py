"""API method registry.

    @api("user.getRank", params=["rankName", "length"])
    def get_rank(ctx): ...  -> dict (becomes data; "time" is added) or raise ApiError(code)

`params` = keys the method understands (from the reverse-engineered client). Anything else the client sends is
logged as category `unknown_params` so new findings surface in the admin UI. `auth=False` for pre-login calls.
"""
import math
from dataclasses import dataclass, field

HANDLERS = {}
INT64 = 2 ** 63 - 1


def game_id(v) -> int:
    """Parse a client-supplied numeric id. str.isdigit() also accepts e.g. '²' (int() then raises) and huge numbers
    overflow SQLite, so only 1..18 ASCII digits are accepted; anything else -> 0."""
    t = str(v if v is not None else "").strip()
    return int(t) if 0 < len(t) <= 18 and t.isascii() and t.isdigit() else 0


class ApiError(Exception):
    """Protocol-level error -> {"code": code, "msg": msg}. Client meanings: see docs/protocol.md and the notes."""

    def __init__(self, code: int, msg: str = ""):
        super().__init__(f"{code} {msg}")
        self.code = code
        self.msg = msg


@dataclass
class Handler:
    method: str
    fn: object
    params: list
    auth: bool
    doc: str


@dataclass
class Ctx:
    method: str
    params: dict
    now: int
    lang: str
    ip: str
    headers: dict
    token: str = ""
    user: object = None          # sqlite Row of users (auth methods)
    extra: dict = field(default_factory=dict)   # notes for the request log

    @property
    def uid(self) -> int:
        return self.user["id"] if self.user is not None else 0

    def p(self, key, default=""):
        v = self.params.get(key)
        return default if v is None else v

    def p_int(self, key, default=0):
        """Lenient int (culture decimals accepted), clamped to SQLite's int64 range; garbage / inf / nan -> default."""
        f = self.p_float(key, None)
        if f is None:
            return default
        return max(-INT64, min(INT64, int(f)))

    def p_float(self, key, default=0.0):
        """Client floats are written with the device culture ("0,03" on ru-RU). inf / nan -> default."""
        try:
            v = float(str(self.params.get(key, default)).replace(",", "."))
        except (TypeError, ValueError):
            return default
        return v if math.isfinite(v) else default

    def p_id(self, key) -> int:
        """Numeric id parameter (user / guild / boss id); 0 when missing, not ASCII digits or out of int64 range."""
        return game_id(self.params.get(key))


COMMON_PARAMS = {"token", "keys"}


def api(method, params=(), auth=True):
    def deco(fn):
        HANDLERS[method] = Handler(method, fn, list(params), auth, (fn.__doc__ or "").strip())
        return fn
    return deco
