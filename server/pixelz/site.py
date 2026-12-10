"""Landing site: the archived furysurvivor.com mirror served as the server's public web pages.

GET/HEAD requests that are not admin / hot-update / API are resolved against SITE_DIR (env PIXELZ_SITE, default
<repo>/archive/furysurvivor.com). "/" and directories -> index.html; "/news" -> news.html or news/index.html.
Archive bookkeeping (cdx/, MANIFEST.json, REPORT.md, dot-files) is never served. Misses fall through to the
request journal as non_api (as before).
"""
import mimetypes
import os

from starlette.responses import FileResponse, HTMLResponse, Response

from . import config

SITE_DIR = os.path.abspath(os.environ.get("PIXELZ_SITE", os.path.join(config.SERVER_DIR, "..", "archive",
                                                                      "furysurvivor.com")))
HIDDEN_TOP = {"cdx", "manifest.json", "report.md", "_tools", "_raw"}
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")


def resolve(path: str):
    """Map a URL path to a file inside SITE_DIR, or None."""
    if not os.path.isdir(SITE_DIR):
        return None
    rel = path.lstrip("/").split("?", 1)[0]
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if any(p == ".." or p.startswith(".") for p in parts):
        return None
    # Windows ignores trailing dots/spaces and ':' starts an NTFS stream ("/cdx./x" opens "cdx\x")
    if any(p != p.rstrip(". ") or ":" in p for p in parts):
        return None
    if parts and parts[0].lower() in HIDDEN_TOP:
        return None
    base = os.path.abspath(os.path.join(SITE_DIR, *parts))
    if not (base == SITE_DIR or base.startswith(SITE_DIR + os.sep)):
        return None
    for cand in (base, os.path.join(base, "index.html"), os.path.join(base, "index.htm"), base + ".html", base + ".htm"):
        if os.path.isfile(cand):
            return cand
    return None


FALLBACK = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Fury Survivor: Pixel Z — server</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>body{font-family:system-ui,sans-serif;max-width:40em;
margin:4em auto;padding:0 1em;line-height:1.5;color:#222}code{background:#f2f2f2;padding:.1em .3em}</style></head><body>
<h1>Fury Survivor: Pixel Z</h1><p>Preservation game server is running.</p>
<p>The archived furysurvivor.com website is not installed yet (expected in <code>archive/furysurvivor.com</code>).</p>
<p><a href="/admin/">Administration</a></p></body></html>"""


def response(path: str):
    f = resolve(path)
    if f is None:
        clean = path.strip("/").split("?", 1)[0].lower()
        if clean in ("", "index.html"):           # no mirror (yet): built-in landing page instead of a 404
            return HTMLResponse(FALLBACK)
        if clean == "favicon.ico":                 # browser noise, not worth a journal entry
            return Response(status_code=204)
        return None
    mt = mimetypes.guess_type(f)[0] or "application/octet-stream"
    if mt.startswith("text/") or mt in ("application/javascript", "application/json"):
        mt += "; charset=utf-8"
    return FileResponse(f, media_type=mt, headers={"Cache-Control": "public, max-age=3600"})
