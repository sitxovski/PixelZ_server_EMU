"""Minimal client for the game API, speaking exactly what the v1.070 client sends (see docs/protocol.md).

    from hero_client import HeroClient
    c = HeroClient(token="...", lang="ru")
    resp = c.call("user.getRank", {"rankName": "base_city_level", "length": "20"})
"""
import gzip
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import hero_crypto as hc  # noqa: E402

DEFAULT_BASE = "http://game-global-hero.leiting.com/"


class HeroClient:
    def __init__(self, token=None, lang="ru", base=DEFAULT_BASE, version="1.907", timeout=20):
        self.token, self.lang, self.base, self.version, self.timeout = token, lang, base, version, timeout

    def build(self, method, params=None, with_token=True):
        params = dict(params or {})
        if with_token and self.token:
            params["token"] = self.token
        plain = "&".join("%s=%s" % (k, urllib.parse.quote(str(v), safe="")) for k, v in params.items())
        k = random.randrange(10)
        body = hc.encrypt(plain, k)
        ts = int(time.time())
        headers = {
            "Content-Type": "application/json", "hero-version": self.version, "hero-lang": self.lang,
            "hero-device": "android", "herot1": hc.sign(ts, body), "herots": str(ts), "herot5": hc.make_herot5(k),
            "User-Agent": "BestHTTP", "Accept-Encoding": "gzip, identity",
        }
        return self.base + method, body, headers, plain

    def call(self, method, params=None, with_token=True):
        url, body, headers, plain = self.build(method, params, with_token)
        req = urllib.request.Request(url, data=body.encode(), headers=headers, method="POST")
        def body_of(resp):
            data = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip" or data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            return data.decode(errors="replace")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                raw, status, rh = body_of(r), r.status, dict(r.headers)
        except urllib.error.HTTPError as e:
            raw, status, rh = body_of(e), e.code, dict(e.headers)
        h5 = rh.get("herot5") or rh.get("Herot5")
        out = {"method": method, "request_plain": plain, "status": status, "response_headers": rh}
        if h5 and raw:
            text = hc.decode_response(raw, hc.key_from_herot5(h5))
            try:
                out["response"] = json.loads(text)
            except ValueError:
                out["response"] = text
        else:
            out["response_raw"] = raw[:2000]
        return out
