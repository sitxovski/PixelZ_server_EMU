"""Static fix for the comma-locale bug in Fury Survivor: Pixel Z (v1.070 arm64 libil2cpp.so).

Bug: GameDataEditor's MiniJSON parses floats with Double.TryParse(string, out) in the *current* culture.
On ru-RU/de-DE/... every float in the game database becomes 0 → tutorial monsters get speed 0 →
PolyNavAgent 0/0 → NaN position → monsters vanish → soft-lock (see docs/tutorial_bug.md).

Fix: make the current culture always the invariant one. Every path to it goes through
Thread.get_CurrentCulture (callers: NumberFormatInfo.CurrentInfo, CultureInfo.get_CurrentCulture).
Both entry points get a single `B CultureInfo.get_InvariantCulture` (that getter ignores its arguments).

Also (user request 2026-12-06): frame-rate options 30/35/40 FPS -> 60/90/120 FPS. Application.targetFrameRate is set
only from immediates in V_Gameing_UI_Root.resetFps (on pause-menu init, saved curFpsSet 1/2/3), changeFpsVal (button)
and XLuaFramework.Main.Awake (startup default). Each `mov w0,#N` is rewritten (see FPS_SITES). Labels: hotfix/fps120.lua.

Usage: python tools/patch_culture.py <libil2cpp.so in> <libil2cpp.so out>
"""
import hashlib
import struct
import sys

from elftools.elf.elffile import ELFFile

INVARIANT = 0x384C2C8  # System.Globalization.CultureInfo.get_InvariantCulture
SITES = {
    # VA: (name, expected original first instruction bytes)
    0x38FAFD4: ("System.Threading.Thread.get_CurrentCulture", bytes.fromhex("fe4fbfa9")),           # stp x30, x19, [sp,#-0x10]!
    0x384C328: ("System.Globalization.CultureInfo.get_CurrentCulture", bytes.fromhex("fe0f1ff8")),  # str x30, [sp,#-0x10]!
}



def movz_w0(imm):
    return struct.pack("<I", 0x52800000 | (imm << 5))


FPS_MAP = {30: 60, 35: 90, 40: 120}     # curFpsSet 1 (normal) / 2 (medium) / 3 (high)
FPS_SITES = {
    # VA: (where, original fps)
    0x1B1A198: ("XLuaFramework.Main.Awake default", 35),
    0x2BA99D4: ("V_Gameing_UI_Root.resetFps set=1", 30),
    0x2BA9978: ("V_Gameing_UI_Root.resetFps set=2", 35),
    0x2BA9A30: ("V_Gameing_UI_Root.resetFps set=3", 40),
    0x2BAEC70: ("V_Gameing_UI_Root.changeFpsVal ->1", 30),
    0x2BAEBF0: ("V_Gameing_UI_Root.changeFpsVal ->2", 35),
    0x2BAECF0: ("V_Gameing_UI_Root.changeFpsVal ->3", 40),
}


def b_insn(pc, target):
    off = (target - pc) // 4
    assert -(1 << 25) <= off < (1 << 25)
    return struct.pack("<I", 0x14000000 | (off & 0x3FFFFFF))


def va_to_off(path, va):
    with open(path, "rb") as f:
        for s in ELFFile(f).iter_segments():
            if s["p_type"] == "PT_LOAD" and s["p_vaddr"] <= va < s["p_vaddr"] + s["p_filesz"]:
                return va - s["p_vaddr"] + s["p_offset"]
    raise ValueError("VA 0x%X not in a LOAD segment" % va)


def main():
    src, dst = sys.argv[1:3]
    data = bytearray(open(src, "rb").read())
    print("input  sha256", hashlib.sha256(data).hexdigest())
    for va, (name, expect) in SITES.items():
        off = va_to_off(src, va)
        cur = bytes(data[off:off + 4])
        new = b_insn(va, INVARIANT)
        if cur == new:
            print("already patched: %s @ 0x%X" % (name, va))
            continue
        if cur != expect:
            sys.exit("unexpected bytes at %s (0x%X, file 0x%X): %s, expected %s — wrong build?"
                     % (name, va, off, cur.hex(), expect.hex()))
        data[off:off + 4] = new
        print("patched %s @ VA 0x%X (file 0x%X): %s -> %s" % (name, va, off, cur.hex(), new.hex()))
    for va, (name, fps) in FPS_SITES.items():
        off = va_to_off(src, va)
        cur, old, new = bytes(data[off:off + 4]), movz_w0(fps), movz_w0(FPS_MAP[fps])
        if cur == new:
            print("already patched: %s @ 0x%X" % (name, va))
            continue
        if cur != old:
            sys.exit("unexpected bytes at %s (0x%X): %s, expected %s" % (name, va, cur.hex(), old.hex()))
        data[off:off + 4] = new
        print("patched %s @ VA 0x%X: %d -> %d FPS" % (name, va, fps, FPS_MAP[fps]))
    open(dst, "wb").write(data)
    print("output sha256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
