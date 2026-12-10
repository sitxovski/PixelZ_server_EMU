"""Wire crypto of the game API — see docs/protocol.md (verified byte-for-byte against the v1.070 client).

body = base64(AES-256-CBC(KEYS[k], IV, plaintext, PKCS7)); k = digit at index 13 of header `herot5` (both directions);
herot1 = MD5_upper("1234asdf_" + herots + "_" + body[:100]).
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
SIGN_BODY_CHARS = 100
KEY_POS = 13


def _cipher(k: int):
    return AES.new(KEYS[k].encode(), AES.MODE_CBC, IV)


def encrypt(plain: str, k: int) -> str:
    return base64.b64encode(_cipher(k).encrypt(pad(plain.encode("utf-8"), 16))).decode()


def decrypt(body: str, k: int) -> str:
    raw = _cipher(k).decrypt(base64.b64decode(body))
    n = raw[-1] if raw else 0
    if 1 <= n <= 16 and raw.endswith(bytes([n]) * n):
        raw = raw[:-n]
    return raw.rstrip(b"\0").decode("utf-8", "replace")


def key_from_herot5(h: str) -> int:
    return int(h[KEY_POS])


def make_herot5(k: int) -> str:
    s = [random.choice(string.ascii_lowercase + string.digits) for _ in range(20)]
    s[KEY_POS] = str(k)
    return "".join(s)


def sign(ts, body: str) -> str:
    return hashlib.md5(f"{SIGN_SALT}_{ts}_{body[:SIGN_BODY_CHARS]}".encode()).hexdigest().upper()


def parse_params(plain: str) -> dict:
    return {k: v for k, v in urllib.parse.parse_qsl(plain, keep_blank_values=True)}
