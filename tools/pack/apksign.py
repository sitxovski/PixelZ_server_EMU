"""Pure-Python APK rewriting + APK Signature Scheme v2 signing (no Java, no Android SDK).

Used by the portable pack's set_server_address tool to change one file inside a split APK and re-sign it with the
pack key, so it keeps installing together with the other splits (all splits of one app must carry the same
certificate). The game's minSdkVersion is 25, so a v2 signature alone is enough (v1/JAR signing is only needed below
API 24; v3 only adds key rotation, which we don't use).

Only what we need is implemented: RSA keys (RSASSA-PKCS1-v1_5 + SHA-256, algorithm id 0x0103), non-ZIP64 archives.
Reference: https://source.android.com/docs/security/features/apksigning/v2

  rewrite_apk(src, dst, replace={name: bytes or None}, key_pem=..., cert_pem=...)
     copies every entry of src raw (no recompression), drops the old JAR signature files in META-INF, replaces /
     adds / removes the entries in `replace` (None = remove), aligns STORED entries (4 bytes, .so 4096 bytes like
     `zipalign -p 4`), then signs the result with v2.
  read_entry(path, name) -> bytes | None
"""
import hashlib
import struct
import zlib

from Crypto.Hash import SHA256
from Crypto.PublicKey import RSA
from Crypto.Signature import pkcs1_15

EOCD_SIG = 0x06054B50
CD_SIG = 0x02014B50
LFH_SIG = 0x04034B50
SIG_BLOCK_MAGIC = b"APK Sig Block 42"
V2_BLOCK_ID = 0x7109871A
ALGO_RSA_PKCS1_SHA256 = 0x0103
CHUNK = 1024 * 1024


class ApkError(Exception):
    pass


# ---------------------------------------------------------------- zip reading
def _find_eocd(data: bytes) -> int:
    # EOCD is 22 bytes + up to 65535 bytes of comment at the very end.
    start = max(0, len(data) - 22 - 65535)
    i = data.rfind(struct.pack("<I", EOCD_SIG), start)
    while i >= 0:
        comment_len = struct.unpack_from("<H", data, i + 20)[0]
        if i + 22 + comment_len == len(data):
            return i
        i = data.rfind(struct.pack("<I", EOCD_SIG), start, i)
    raise ApkError("not a zip file (no end of central directory record)")


def _entries(data: bytes):
    eocd = _find_eocd(data)
    (_, disk, cd_disk, n_disk, n, cd_size, cd_off, _) = struct.unpack_from("<IHHHHIIH", data, eocd)
    if disk or cd_disk or n != n_disk or cd_off == 0xFFFFFFFF or n == 0xFFFF:
        raise ApkError("multi-disk / ZIP64 archives are not supported")
    out, p = [], cd_off
    for _ in range(n):
        if struct.unpack_from("<I", data, p)[0] != CD_SIG:
            raise ApkError("bad central directory")
        (ver_made, ver_need, flags, method, mtime, mdate, crc, csize, usize, nlen, elen, clen,
         _disk, iattr, eattr, lho) = struct.unpack_from("<HHHHHHIIIHHHHHII", data, p + 4)
        name = data[p + 46:p + 46 + nlen]
        if csize == 0xFFFFFFFF or usize == 0xFFFFFFFF or lho == 0xFFFFFFFF:
            raise ApkError("ZIP64 entries are not supported")
        if struct.unpack_from("<I", data, lho)[0] != LFH_SIG:
            raise ApkError("bad local header for %r" % name)
        lnlen, lelen = struct.unpack_from("<HH", data, lho + 26)
        doff = lho + 30 + lnlen + lelen
        out.append(dict(name=name, ver_made=ver_made, ver_need=ver_need, flags=flags, method=method,
                        mtime=mtime, mdate=mdate, crc=crc, csize=csize, usize=usize, iattr=iattr, eattr=eattr,
                        raw=data[doff:doff + csize]))
        p += 46 + nlen + elen + clen
    return out


def read_entry(path: str, name: str):
    data = open(path, "rb").read()
    for e in _entries(data):
        if e["name"].decode("utf-8", "replace") == name:
            if e["method"] == 0:
                return e["raw"]
            if e["method"] == 8:
                return zlib.decompress(e["raw"], -15)
            raise ApkError("unsupported compression method %d" % e["method"])
    return None


def _is_jar_sig(name: str) -> bool:
    if not name.startswith("META-INF/") or "/" in name[9:]:
        return False
    up = name[9:].upper()
    return up == "MANIFEST.MF" or up.endswith((".SF", ".RSA", ".DSA", ".EC")) or up.startswith("SIG-")


# ---------------------------------------------------------------- zip writing
def _build_zip(entries) -> bytes:
    body, cd = bytearray(), bytearray()
    for e in entries:
        name = e["name"]
        flags = e["flags"] & ~0x0008          # sizes go into the local header, no data descriptor
        lho = len(body)
        extra = b""
        if e["method"] == 0:                  # zipalign: data of STORED entries starts on a 4 (or 4096) boundary
            align = 4096 if name.endswith(b".so") else 4
            pad = (-(lho + 30 + len(name))) % align
            if pad:
                extra = b"\0" * pad
        body += struct.pack("<IHHHHHIIIHH", LFH_SIG, e["ver_need"], flags, e["method"], e["mtime"], e["mdate"],
                            e["crc"], len(e["raw"]), e["usize"], len(name), len(extra))
        body += name + extra + e["raw"]
        cd += struct.pack("<IHHHHHHIIIHHHHHII", CD_SIG, e["ver_made"], e["ver_need"], flags, e["method"],
                          e["mtime"], e["mdate"], e["crc"], len(e["raw"]), e["usize"], len(name), 0, 0, 0,
                          e["iattr"], e["eattr"], lho)
        cd += name
    eocd = struct.pack("<IHHHHIIH", EOCD_SIG, 0, 0, len(entries), len(entries), len(cd), len(body), 0)
    if len(body) >= 0xFFFFFFFF or len(entries) >= 0xFFFF:
        raise ApkError("result would need ZIP64")
    return bytes(body), bytes(cd), eocd


def _new_entry(name: str, content: bytes, template=None):
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = comp.compress(content) + comp.flush()
    method = 8
    if len(raw) >= len(content):
        raw, method = content, 0
    t = template or {}
    return dict(name=name.encode("utf-8"), ver_made=t.get("ver_made", 20), ver_need=20, flags=0x0800 if not
                name.isascii() else 0, method=method, mtime=t.get("mtime", 0), mdate=t.get("mdate", 0x21),
                crc=zlib.crc32(content) & 0xFFFFFFFF, csize=len(raw), usize=len(content), iattr=0,
                eattr=t.get("eattr", 0), raw=raw)


# ---------------------------------------------------------------- v2 signing
def _lp(b: bytes) -> bytes:
    return struct.pack("<I", len(b)) + b


def _content_digest(sections) -> bytes:
    chunk_digests = []
    for sec in sections:
        for i in range(0, len(sec), CHUNK):
            c = sec[i:i + CHUNK]
            chunk_digests.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunk_digests)) + b"".join(chunk_digests)).digest()


def _pem_blocks(text: str, kind: str):
    out, cur = [], None
    for line in text.splitlines():
        line = line.strip()
        if line == "-----BEGIN %s-----" % kind:
            cur = []
        elif line == "-----END %s-----" % kind and cur is not None:
            import base64
            out.append(base64.b64decode("".join(cur)))
            cur = None
        elif cur is not None:
            cur.append(line)
    return out


def sign_v2(body: bytes, cd: bytes, eocd: bytes, key_pem: str, cert_pem: str) -> bytes:
    key = RSA.import_key(key_pem)
    certs = _pem_blocks(cert_pem, "CERTIFICATE")
    if not certs:
        raise ApkError("no certificate in cert PEM")
    # The digest covers the EOCD with its CD offset pointing at where the signing block will start (= len(body)),
    # which is exactly what _build_zip already wrote.
    digest = _content_digest([body, cd, eocd])
    signed_data = (_lp(_lp(struct.pack("<I", ALGO_RSA_PKCS1_SHA256) + _lp(digest)))
                   + _lp(b"".join(_lp(c) for c in certs))
                   + _lp(b""))
    sig = pkcs1_15.new(key).sign(SHA256.new(signed_data))
    signer = (_lp(signed_data)
              + _lp(_lp(struct.pack("<I", ALGO_RSA_PKCS1_SHA256) + _lp(sig)))
              + _lp(key.publickey().export_key("DER")))
    v2_value = _lp(_lp(signer))
    pair = struct.pack("<QI", 4 + len(v2_value), V2_BLOCK_ID) + v2_value
    size = len(pair) + 8 + 16                 # pairs + trailing size field + magic
    block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + SIG_BLOCK_MAGIC
    cd_off = len(body) + len(block)
    eocd = eocd[:16] + struct.pack("<I", cd_off) + eocd[20:]
    return body + block + cd + eocd


def rewrite_apk(src: str, dst: str, replace: dict, key_pem: str, cert_pem: str) -> None:
    data = open(src, "rb").read()
    entries, seen = [], set()
    for e in _entries(data):
        name = e["name"].decode("utf-8", "replace")
        if _is_jar_sig(name):
            continue
        if name in replace:
            seen.add(name)
            if replace[name] is None:
                continue
            e = _new_entry(name, replace[name], e)
        entries.append(e)
    for name, content in replace.items():
        if name not in seen and content is not None:
            entries.append(_new_entry(name, content))
    body, cd, eocd = _build_zip(entries)
    out = sign_v2(body, cd, eocd, key_pem, cert_pem)
    with open(dst, "wb") as f:
        f.write(out)


def cert_sha256(cert_pem: str) -> str:
    return hashlib.sha256(_pem_blocks(cert_pem, "CERTIFICATE")[0]).hexdigest()
