"""Point the patched game APK set at a server address (portable pack tool).

  set_server_address.cmd                      interactive: shows the current address and this PC's IPs, asks
  set_server_address.cmd 192.168.1.20         -> http://192.168.1.20:8080/
  set_server_address.cmd 192.168.1.20:9000    -> http://192.168.1.20:9000/
  set_server_address.cmd http://my-pc.example.ts.net:8080/
  set_server_address.cmd --show               print the current address only

What it does: the game reads assets/BuildSet.txt from split_UnityStreamingAssetsPack.apk at start-up (see
docs/client_patches.md "Server redirect"). This tool writes a new BuildSet.txt into that split and re-signs it with
the pack key (keys/signing_key.pem + keys/signing_cert.pem), the same certificate as the other three splits, so the
set still installs together and updates an existing install without losing data. Nothing else changes.

Layout (relative to the pack root, overridable): apk/*.apk, keys/signing_key.pem, keys/signing_cert.pem.
"""
import argparse
import ipaddress
import os
import re
import socket
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))   # repo layout: make_buildset.py is in tools/

import apksign  # noqa: E402
from make_buildset import render  # noqa: E402

SPLIT = "split_UnityStreamingAssetsPack.apk"
ENTRY = "assets/BuildSet.txt"
DEFAULT_PORT = 8080


def pack_root():
    # tools live in <pack>/tools/ ; in the repo (tools/pack/) pass --root explicitly
    return os.path.abspath(os.path.join(HERE, ".."))


def normalize(addr: str) -> str:
    addr = addr.strip().strip('"').strip("'")
    if not addr:
        raise ValueError("empty address")
    if not re.match(r"^https?://", addr, re.I):
        addr = "http://" + addr
    m = re.match(r"^(https?)://(\[[0-9a-fA-F:.]+\]|[^/:\s\[\]]+)(?::(\d{1,5}))?/?$", addr, re.I)
    if not m:
        raise ValueError("expected an address like 192.168.1.20, 192.168.1.20:8080 or http://host:8080/ "
                         "(no path, no spaces)")
    scheme, host, port = m.group(1).lower(), m.group(2), m.group(3)
    if host.lower() in ("localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0"):
        raise ValueError("%s would point the phone at itself - use this PC's network address instead" % host)
    port = int(port) if port else (DEFAULT_PORT if scheme == "http" else 443)
    if not 0 < port < 65536:
        raise ValueError("bad port %d" % port)
    default = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    return "%s://%s%s/" % (scheme, host, "" if default else ":%d" % port)


def current_address(apk: str):
    data = apksign.read_entry(apk, ENTRY)
    if data is None:
        return None
    for line in data.decode("utf-8", "replace").splitlines():
        if line.strip().startswith("PLAY_SERVER_ADDRESS="):
            return line.split("=", 1)[1].strip()
    return None


def local_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # the address used for the default route
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))        # TEST-NET, nothing is sent for UDP connect
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    out = []
    for ip in sorted(ips):
        a = ipaddress.ip_address(ip)
        if a.is_loopback or a.is_link_local:
            continue
        if a in ipaddress.ip_network("100.64.0.0/10"):
            kind = "Tailscale / VPN"
        elif any(a in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
            kind = "LAN (may also be a virtual adapter: VirtualBox, Hyper-V, VPN...)"
        else:
            kind = "other / virtual"
        out.append((ip, kind))
    return out


def main():
    ap = argparse.ArgumentParser(description="Point the patched game APKs at a server address.")
    ap.add_argument("address", nargs="?", help="IP, IP:port, host name or http://host:port/")
    ap.add_argument("--show", action="store_true", help="only print the current address")
    ap.add_argument("--root", default=pack_root(), help="pack root (contains apk/ and keys/)")
    ap.add_argument("--apk-dir", help="folder with the APKs (default <root>/apk)")
    ap.add_argument("--keys", help="folder with signing_key.pem / signing_cert.pem (default <root>/keys)")
    a = ap.parse_args()

    apk_dir = a.apk_dir or os.path.join(a.root, "apk")
    keys = a.keys or os.path.join(a.root, "keys")
    apk = os.path.join(apk_dir, SPLIT)
    if not os.path.isfile(apk):
        sys.exit("not found: %s" % apk)
    cur = current_address(apk)
    print("APK:             %s" % apk)
    print("Current address: %s" % (cur or "(none - original publisher server)"))
    if a.show:
        return

    addr = a.address
    if not addr:
        ips = local_ips()
        if ips:
            print("\nThis PC's addresses (the phone must be able to reach one of them):")
            for i, (ip, kind) in enumerate(ips, 1):
                print("  %d) %-15s  %s" % (i, ip, kind))
        print("\nEnter a number from the list, or an address (IP, IP:port, host name, http://host:port/).")
        print("Port 8080 is used when none is given. Empty input = cancel.")
        try:
            addr = input("> ").strip()
        except EOFError:
            addr = ""
        if not addr:
            print("Cancelled, nothing changed.")
            return
        if addr.isdigit() and 1 <= int(addr) <= len(ips):
            addr = ips[int(addr) - 1][0]
    try:
        url = normalize(addr)
    except ValueError as e:
        sys.exit("Error: %s" % e)
    if url == cur:
        print("The APK already points at %s - nothing to do." % url)
        return

    key_pem = open(os.path.join(keys, "signing_key.pem"), encoding="ascii").read()
    cert_pem = open(os.path.join(keys, "signing_cert.pem"), encoding="ascii").read()
    content = render(url).encode("utf-8")
    fd, tmp = tempfile.mkstemp(suffix=".apk", dir=apk_dir)
    os.close(fd)
    try:
        apksign.rewrite_apk(apk, tmp, {ENTRY: content}, key_pem, cert_pem)
        if current_address(tmp) != url:
            raise RuntimeError("verification of the rewritten APK failed")
        os.replace(tmp, apk)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    with open(os.path.join(apk_dir, "SERVER_ADDRESS.txt"), "w", encoding="utf-8") as f:
        f.write(url + "\n")
    print("\nDone: the APK set now points at %s" % url)
    print("Install all 4 APKs from %s together (install_apk.cmd or a split-APK installer on the phone)." % apk_dir)


if __name__ == "__main__":
    main()
