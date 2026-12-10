// Dump PolyNavAgent fields of the tutorial monsters (v1.070). Attach to the running game.
'use strict';
const mod = Process.findModuleByName('libil2cpp.so');
const at = (r) => mod.base.add(r);
const getName = new NativeFunction(at(0x3e89c70), 'pointer', ['pointer', 'pointer']);
const getComp = new NativeFunction(at(0x2d9df44), 'pointer', ['pointer', 'pointer']);
const miVM = at(0x42ab9e0).readPointer().readPointer();
const str = (p) => { if (p.isNull()) return null; const n = p.add(0x10).readS32(); return n > 0 ? p.add(0x14).readUtf16String(n) : ''; };
const h = Interceptor.attach(at(0x2a3ca24), {
  onEnter(args) {
    h.detach();
    const arr = args[0].add(0x78).readPointer(), n = arr.add(0x18).readU32(), out = [];
    for (let i = 0; i < n; i++) {
      const go = arr.add(0x20 + i * 8).readPointer();
      const vm = getComp(go, miVM), a = vm.add(0x110).readPointer();
      out.push({ go: str(getName(go, NULL)), maxSpeed: a.add(0x20).readFloat(), stoppingDistance: a.add(0x24).readFloat(),
        avoidRadius: a.add(0x28).readFloat(), lookAheadDistance: a.add(0x2c).readFloat(), repath: a.add(0x30).readU8(),
        restrict: a.add(0x31).readU8(), velocity: [a.add(0x60).readFloat(), a.add(0x64).readFloat()], maxForce: a.add(0x68).readFloat(),
        isStopLoopIng: a.add(0xa9).readU8(), V_Monster_isOpenAi: vm.add(0x140).readU8() });
    }
    send({ kind: 'agents', data: out });
  },
});
