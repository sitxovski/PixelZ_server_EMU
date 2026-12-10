'use strict';
const mod = Process.findModuleByName('libil2cpp.so');
const at = (r) => mod.base.add(r);
const getName = new NativeFunction(at(0x3e89c70), 'pointer', ['pointer', 'pointer']);
const getComp = new NativeFunction(at(0x2d9df44), 'pointer', ['pointer', 'pointer']);
const miVM = at(0x42ab9e0).readPointer().readPointer();
const str = (p) => { if (p.isNull()) return null; const n = p.add(0x10).readS32(); return n > 0 ? p.add(0x14).readUtf16String(n) : ''; };
const h = Interceptor.attach(at(0x2a3ca24), { onEnter(args) {
  h.detach();
  const arr = args[0].add(0x78).readPointer(), n = arr.add(0x18).readU32(), out = [];
  for (let i = 0; i < n; i++) {
    const go = arr.add(0x20 + i * 8).readPointer(), vm = getComp(go, miVM), sp = vm.add(0x270).readPointer();
    out.push({ key: sp.isNull() ? null : str(sp.add(0x10).readPointer()), go: str(getName(go, NULL)), monsterSpRoot: sp.isNull() ? null : sp.toString(),
               speed: sp.isNull() ? null : sp.add(0x44).readFloat(), attack_type: sp.isNull() ? null : sp.add(0x18).readS32(), target_type: sp.isNull() ? null : sp.add(0x1c).readS32(), attack_range: sp.isNull() ? null : sp.add(0x48).readFloat(), isHighDef: sp.isNull() ? null : sp.add(0x3c).readS32(), boss_key: str(vm.add(0x148).readPointer()),
               specialType: vm.add(0x40).readS32(), specialLevel: vm.add(0x44).readS32() });
  }
  send({ kind: 'sp', data: out });
}});
