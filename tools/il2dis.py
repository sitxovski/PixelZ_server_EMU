"""Annotated ARM64 disassembly of IL2CPP methods.

Uses Il2CppDumper's script.json to name call targets, string literals and metadata
(type info / method info) referenced through ADRP+LDR/ADD pairs.

Usage:
  python tools/il2dis.py <libil2cpp.so> <script.json> <method-name-substring | 0xVA> [...]
"""
import bisect
import json
import sys

from capstone import CS_ARCH_ARM64, CS_MODE_ARM, Cs
from elftools.elf.elffile import ELFFile


def load(so_path, script_path):
    data = open(so_path, "rb").read()
    with open(so_path, "rb") as f:
        segs = [(s["p_vaddr"], s["p_offset"], s["p_filesz"])
                for s in ELFFile(f).iter_segments() if s["p_type"] == "PT_LOAD"]
    s = json.load(open(script_path, encoding="utf-8"))
    methods = {}
    for m in s["ScriptMethod"]:
        methods.setdefault(m["Address"], m["Name"])
    refs = {}
    for x in s["ScriptString"]:
        refs[x["Address"]] = 'str "%s"' % x["Value"].replace("\n", "\\n")[:120]
    for x in s["ScriptMetadata"]:
        refs[x["Address"]] = x["Name"]
    for x in s["ScriptMetadataMethod"]:
        refs[x["Address"]] = x["Name"]
    addrs = sorted(set(s["Addresses"]) | set(methods))
    # GOT slots: code loads a pointer (RELATIVE reloc addend) that points at the metadata slot.
    got = {}
    with open(so_path, "rb") as f:
        for sec in ELFFile(f).iter_sections():
            if sec.header["sh_type"] == "SHT_RELA":
                for r in sec.iter_relocations():
                    if r["r_info_type"] == 1027:  # R_AARCH64_RELATIVE
                        got[r["r_offset"]] = r["r_addend"]
    for slot, target in got.items():
        if slot not in refs and target in refs:
            refs[slot] = "&" + refs[target]
    return data, segs, methods, refs, addrs


def va2off(segs, va):
    for vaddr, off, size in segs:
        if vaddr <= va < vaddr + size:
            return va - vaddr + off
    return None


def disasm(ctx, va, max_len=0x4000):
    methods, end = ctx[2], None
    rows = list(annotate(ctx, va, max_len))
    end = rows[-1][0] + 4 if rows else va
    print("// %s @ 0x%X (len 0x%X)" % (methods.get(va, "?"), va, end - va))
    for addr, mn, ops, note in rows:
        print("%8X  %-6s %-40s%s" % (addr, mn, ops, ("; " + note) if note else ""))


def annotate(ctx, va, max_len=0x4000):
    """Yield (address, mnemonic, operands, note) for one method."""
    data, segs, methods, refs, addrs = ctx
    i = bisect.bisect_right(addrs, va)
    end = addrs[i] if i < len(addrs) else va + max_len
    end = min(end, va + max_len)
    off = va2off(segs, va)
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    page = {}
    for ins in md.disasm(data[off:off + (end - va)], va):
        note = ""
        ops = ins.op_str
        if ins.mnemonic == "adrp":
            reg, imm = ops.split(", #")
            page[reg] = int(imm, 16)
        elif ins.mnemonic in ("ldr", "add", "ldrb", "ldrsw") and "[" in ops or ins.mnemonic == "add":
            parts = ops.replace("[", "").replace("]", "").replace("!", "").split(", ")
            if len(parts) >= 3 and parts[1] in page and parts[2].startswith("#"):
                tgt = page[parts[1]] + int(parts[2][1:], 16)
                note = refs.get(tgt) or methods.get(tgt) or ("0x%X" % tgt)
        # A register overwritten by anything but ADRP no longer holds a page address.
        dst = ops.split(", ")[0]
        if ins.mnemonic != "adrp" and dst in page and not ins.mnemonic.startswith(("st", "cmp", "cb", "tb", "b")):
            del page[dst]
        if ins.mnemonic in ("bl", "b") and ops.startswith("#"):
            tgt = int(ops[1:], 16)
            if tgt in methods:
                note = methods[tgt]
            elif not (va <= tgt < end):
                note = "sub_%X" % tgt
        yield ins.address, ins.mnemonic, ops, note


def main():
    so, script, *targets = sys.argv[1:]
    ctx = load(so, script)
    for t in targets:
        if t.lower().startswith("0x"):
            disasm(ctx, int(t, 16))
            continue
        hits = sorted((a, n) for a, n in ctx[2].items() if t in n)
        for a, n in hits:
            disasm(ctx, a)
            print()


if __name__ == "__main__":
    main()
