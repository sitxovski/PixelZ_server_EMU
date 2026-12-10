"""Start the Pixelz server:  .venv\\Scripts\\python -I server\\run.py   (env: PIXELZ_PORT, PIXELZ_HOST, PIXELZ_DATA,
PIXELZ_ADMIN_USER, PIXELZ_ADMIN_PASSWORD)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn  # noqa: E402

from pixelz import config  # noqa: E402

if __name__ == "__main__":
    uvicorn.run("pixelz.app:app", host=config.HOST, port=config.PORT, log_level="info",
                proxy_headers=True, access_log=True)
