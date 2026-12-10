"""Find direct BL/B callers of IL2CPP methods (ARM64) in libil2cpp.so.

Usage:
  python tools/il2xref.py <libil2cpp.so> <script.json> <method-name-substring | 0xVA> [...]
"""
import bisect
import json
import sys

import numpy as np
from elftools.elf.elffile import ELFFile


def main():
    so, script, *targets = sys.argv[1:]
    data = open(so, "rb").read()
    with open(so, "rb") as f:
        # Section headers are unreliable here (.text is too small) — use the executable PT_LOAD segment.
        seg = next(s for s in ELFFile(f).iter_segments() if s["p_type"] == "PT_LOAD" and s["p_flags"] & 1)
        base_va, base_off, size = seg["p_vaddr"], seg["p_offset"], seg["p_filesz"]
    s = json.load(open(script, encoding="utf-8"))
    names = {}
    for m in s["ScriptMethod"]:
        names.setdefault(m["Address"], m["Name"])
    starts = sorted(set(s["Addresses"]) | set(names))

    words = np.frombuffer(data, dtype="<u4", count=size // 4, offset=base_off)
    op = words >> 26
    is_bl = op == 0b100101
    is_b = op == 0b000101
    imm = (words & 0x3FFFFFF).astype(np.int64)
    imm = np.where(imm & 0x2000000, imm - 0x4000000, imm)
    pcs = base_va + np.arange(len(words), dtype=np.int64) * 4
    dests = pcs + imm * 4

    for t in targets:
        if t.lower().startswith("0x"):
            tl = [(int(t, 16), names.get(int(t, 16), t))]
        else:
            tl = sorted((a, n) for a, n in names.items() if t in n)
        for addr, name in tl:
            hits = np.nonzero((is_bl | is_b) & (dests == addr))[0]
            print("== %s @ 0x%X: %d callers" % (name, addr, len(hits)))
            for h in hits:
                pc = int(pcs[h])
                i = bisect.bisect_right(starts, pc) - 1
                fn = starts[i] if i >= 0 else 0
                kind = "bl" if is_bl[h] else "b "
                print("   %s 0x%X  in %s+0x%X" % (kind, pc, names.get(fn, "sub_%X" % fn), pc - fn))


if __name__ == "__main__":
    main()
