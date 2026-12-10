"""Wire crypto of the Fury Survivor: Pixel Z game API (client v1.070, protocol "hero-version 1.907").

Request (client -> server), POST http://game-global-hero.leiting.com/<method>, Content-Type: application/json:
  plain  = "k1=v1&k2=v2&...[&token=<session token>]"   (values URL-escaped, UnityEngine.WWW.EscapeURL)
  body   = base64( AES-256-CBC(key=KEYS[k], iv=IV, plain, PKCS7) )
  headers: hero-version, hero-lang, hero-device,
           herots = unix time, herot1 = MD5_upper("1234asdf_" + herots + "_" + body[:100]),
           herot5 = 20 random [a-z0-9] chars with str(k) at index 13.
Padding: PKCS7 (client AESDecrypt does no unpadding, then TrimEnd()s it).
Response: same body encoding, key index again at herot5[13] of the *response* headers;
  client: decrypt -> UTF-8 -> TrimEnd('\\0') -> WWW.UnEscapeURL -> LitJson {"code": <int|str>, "data": {...,"time"}, "msg"}.
"""
import base64
import hashlib
import random
import string
import urllib.parse

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

KEYS = [
    "12dsfsdf2323dfuio234dsfslkdfoere", "sf3qg3gq3g3gq3g3g4gq4gg4qwgewgwe", "gwqgwgewgqwgwqegqwgwvt4b4b4tb4be",
    "wegwegwegwegwebebrtbnrtbnrtntrnt", "dfbdfbdfbdfbdfbdfbdbdfbfdbdnhtn4", "werfwerwfwegwehghwewrgwgewgwesdg",
    "gsdgsgsggsgsgbrtnbrnrnrnrtn33bvb", "dfn4trh45h45hergergerebreerafvfw", "gwegwgwegqvernreherherherhev3244",
    "erthrehrthrjrjrjjwfwqrwt34tegegr",
]
IV = b"jkljsd543serw9ou"
SIGN_SALT = "1234asdf"
KEY_POS = 13


def _cipher(k):
    return AES.new(KEYS[k].encode(), AES.MODE_CBC, IV)


def encrypt(plain: str, k: int) -> str:
    """PKCS7-padded, as both the client and the original server send it."""
    return base64.b64encode(_cipher(k).encrypt(pad(plain.encode("utf-8"), 16))).decode()


def decrypt(body, k: int) -> str:
    raw = _cipher(k).decrypt(base64.b64decode(body))
    n = raw[-1] if raw else 0
    if 1 <= n <= 16 and raw.endswith(bytes([n]) * n):   # PKCS7
        raw = raw[:-n]
    return raw.rstrip(b"\0").decode("utf-8", "replace")


def key_from_herot5(h: str) -> int:
    return int(h[KEY_POS])


def make_herot5(k: int) -> str:
    s = [random.choice(string.ascii_lowercase + string.digits) for _ in range(20)]
    s[KEY_POS] = str(k)
    return "".join(s)


SIGN_BODY_CHARS = 100   # Request.send signs only body.Substring(0, min(100, len)); a wrong herot1 -> HTTP 404


def sign(ts: int, body: str) -> str:
    return hashlib.md5(f"{SIGN_SALT}_{ts}_{body[:SIGN_BODY_CHARS]}".encode()).hexdigest().upper()


def parse_params(plain: str) -> dict:
    return {k: v for k, v in urllib.parse.parse_qsl(plain, keep_blank_values=True)}


def decode_response(body, k: int) -> str:
    return urllib.parse.unquote(decrypt(body, k))
