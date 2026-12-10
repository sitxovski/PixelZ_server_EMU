"""Static server configuration (paths, ports). Everything gameplay-related lives in the DB `settings` table."""
import os

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.abspath(os.environ.get("PIXELZ_DATA") or os.path.join(SERVER_DIR, "data"))   # absolute: cwd-proof
LOG_DIR = os.path.join(DATA_DIR, "logs")
DB_PATH = os.path.join(DATA_DIR, "pixelz.db")
HOTUPDATE_DIR = os.path.join(DATA_DIR, "hotupdate")      # zips served for game.getVersion updates

HOST = os.environ.get("PIXELZ_HOST") or "0.0.0.0"
PORT = int(os.environ.get("PIXELZ_PORT") or "8080")
ADMIN_USER = os.environ.get("PIXELZ_ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("PIXELZ_ADMIN_PASSWORD", "")   # empty -> generated on first start, stored in data/

for d in (DATA_DIR, LOG_DIR, HOTUPDATE_DIR):
    os.makedirs(d, exist_ok=True)
