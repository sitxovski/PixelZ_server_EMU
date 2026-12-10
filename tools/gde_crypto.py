"""Decrypt / encrypt the GameDataEditor database of Fury Survivor: Pixel Z.

Key asset  : z_water_floor_images_2 (base64 of a .NET BinaryFormatter GDECrypto {Salt, IV, Pass})
Data asset : z_sand_floor_images_3  (AES-256-CBC, PKCS7; key = Rfc2898DeriveBytes(Pass, Salt, 1000, SHA1)[:32])

Usage:
  python tools/gde_crypto.py decrypt <key.bin> <encrypted> <out.json>
  python tools/gde_crypto.py encrypt <key.bin> <in.json>   <out.bytes>
"""
import hashlib
import re
import sys

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad


def parse_key(blob: bytes):
    # BinaryFormatter: LengthPrefixedString record (0x06 id len str) for Pass,
    # ArraySinglePrimitive records (0x0F id len 0x02 bytes) for Salt and IV, in member order Salt, IV.
    pw = re.search(rb"\x06\x05\x00\x00\x00(.)", blob, re.S)
    n = pw.group(1)[0]
    password = blob[pw.end():pw.end() + n].decode()
    arrays = [m for m in re.finditer(rb"\x0f(\x03|\x04)\x00\x00\x00\x10\x00\x00\x00\x02", blob)]
    salt = blob[arrays[0].end():arrays[0].end() + 16]
    iv = blob[arrays[1].end():arrays[1].end() + 16]
    return password, salt, iv


def cipher(key_blob):
    password, salt, iv = parse_key(key_blob)
    key = hashlib.pbkdf2_hmac("sha1", password.encode(), salt, 1000, 32)
    return key, iv


def main():
    mode, key_path, src, dst = sys.argv[1:5]
    key, iv = cipher(open(key_path, "rb").read())
    data = open(src, "rb").read()
    if mode == "decrypt":
        out = unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(data), 16)
    else:
        out = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(data, 16))
    open(dst, "wb").write(out)
    print(mode, len(data), "->", len(out))


if __name__ == "__main__":
    main()
