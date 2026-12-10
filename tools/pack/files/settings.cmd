@rem Pixelz portable pack settings (used by start_server.cmd and the autostart task).
@rem Port the game server listens on. If you change it, also run set_server_address.cmd with the new port.
set PIXELZ_PORT=8080
@rem Network interface: 0.0.0.0 = all (needed so the phone can connect).
set PIXELZ_HOST=0.0.0.0
@rem Optional fixed admin login (otherwise the password is generated into server\data\admin_password.txt).
@rem set PIXELZ_ADMIN_USER=admin
@rem set PIXELZ_ADMIN_PASSWORD=change-me
