"""ASGI app: game API (POST /<method>), hot-update downloads, admin UI (/admin), archived website as the landing
page (GET, pixelz/site.py), everything else journaled."""
import os

from starlette.responses import FileResponse, RedirectResponse, Response
from fastapi import FastAPI, Request

from . import config, db, gateway, site
from . import handlers  # noqa: F401  (registers handlers)

db.init()
handlers.bots.start()          # bot players (create/extend at startup, keep them online)

app = FastAPI(title="Pixelz server", docs_url=None, redoc_url=None, openapi_url=None)

try:
    from .admin import router as admin_router          # noqa: E402
    app.include_router(admin_router)
except ImportError:                                      # admin UI missing or broken: keep the game API up, but say why
    import traceback
    print("admin UI NOT available - import failed:")
    traceback.print_exc()


@app.get("/admin", include_in_schema=False)
def admin_slash():
    return RedirectResponse("/admin/", status_code=307)


@app.get("/hotupdate/{name}")
def hotupdate(name: str):
    path = os.path.join(config.HOTUPDATE_DIR, os.path.basename(name))
    if not os.path.isfile(path):
        return Response(status_code=404)
    return FileResponse(path, media_type="application/zip")


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
async def catch_all(path: str, request: Request):
    if request.method == "POST" and gateway.is_api_path(path):
        request.path_params["method"] = path.strip("/")
        return await gateway.api_endpoint(request)
    if request.method in ("GET", "HEAD"):
        page = site.response(path)              # archived furysurvivor.com = landing site
        if page is not None:
            return page
    return await gateway.non_api_endpoint(request)
