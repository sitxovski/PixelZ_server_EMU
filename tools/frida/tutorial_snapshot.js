// Snapshot the tutorial monsters' state (position, visibility, AI, data) from GuideFirst.Update.
// v1.070 RVAs. Attach to the running game.
'use strict';

const mod = Process.findModuleByName('libil2cpp.so');
const at = (rva) => mod.base.add(rva);
const nf = (rva, ret, args) => new NativeFunction(at(rva), ret, args);

const V3 = ['float', 'float', 'float'];
const getName = nf(0x3e89c70, 'pointer', ['pointer', 'pointer']);
const goTransform = nf(0x3e864d8, 'pointer', ['pointer', 'pointer']);
const compTransform = nf(0x3e83230, 'pointer', ['pointer', 'pointer']);
const getPos = nf(0x3e8e5c8, V3, ['pointer', 'pointer']);
const getScale = nf(0x3e8edf8, V3, ['pointer', 'pointer']);
const activeSelf = nf(0x3e865d8, 'bool', ['pointer', 'pointer']);
const activeInH = nf(0x3e86614, 'bool', ['pointer', 'pointer']);
const rEnabled = nf(0x3e6adf4, 'bool', ['pointer', 'pointer']);
const rVisible = nf(0x3e6ae74, 'bool', ['pointer', 'pointer']);
const rOrder = nf(0x3e6aff4, 'int', ['pointer', 'pointer']);
const spColor = nf(0x3e90414, ['float', 'float', 'float', 'float'], ['pointer', 'pointer']);
const getParent = nf(0x3e8ef30, 'pointer', ['pointer', 'pointer']);
const getComp = nf(0x2d9df44, 'pointer', ['pointer', 'pointer']);           // GameObject.GetComponent<T>
const miGetVMonster = at(0x42ab9e0).readPointer().readPointer();            // MethodInfo GetComponent<V_Monster>
const golbal = at(0x42a69f8).readPointer().readPointer();                    // MyGameGolbal klass

function str(p) {
  if (p.isNull()) return null;
  const len = p.add(0x10).readS32();
  return len > 0 ? p.add(0x14).readUtf16String(len) : '';
}
const name = (o) => (o.isNull() ? null : str(getName(o, NULL)));
const r2 = (v) => v.map((x) => Math.round(x * 100) / 100);

function monster(go) {
  const tr = goTransform(go, NULL);
  const o = { name: name(go), activeSelf: !!activeSelf(go, NULL), activeInHierarchy: !!activeInH(go, NULL),
              pos: r2(getPos(tr, NULL)), scale: r2(getScale(tr, NULL)), parent: name(getParent(tr, NULL)) };
  const vm = getComp(go, miGetVMonster);
  if (vm.isNull()) { o.V_Monster = null; return o; }
  const sp = vm.add(0xf8).readPointer();
  const ai = vm.add(0x108).readPointer();
  const nav = vm.add(0x110).readPointer();
  const mo = vm.add(0x78).readPointer();
  Object.assign(o, {
    isDead: vm.add(0x9c).readU8(), isOpenAi: vm.add(0x140).readU8(), isUseLoad: vm.add(0x279).readU8(),
    isInRoom: vm.add(0x1fc).readU8(), specialType: vm.add(0x40).readS32(), prefab: vm.add(0x20).readS32(),
    monsterObj: mo.isNull() ? null : { baseData: mo.add(0x10).readPointer().toString() },
    sp: sp.isNull() ? null : { enabled: !!rEnabled(sp, NULL), visible: !!rVisible(sp, NULL), order: rOrder(sp, NULL),
                                color: r2(spColor(sp, NULL)) },
    ai: ai.isNull() ? null : { enabled: !!rEnabled.call ? null : null },
    nav: nav.isNull() ? null : nav.toString(),
  });
  return o;
}

let count = 0, last = 0;
const hook = Interceptor.attach(at(0x2a3ca24), {   // GuideFirst.Update
  onEnter(args) {
    const now = Date.now();
    if (now - last < 1500) return;
    last = now;
    const self = args[0];
    const out = { isBattleOver: self.add(0x100).readU8(), isGuideStart: self.add(0x101).readU8(), monsters: [] };
    try {
      const statics = golbal.add(0xb8).readPointer();
      const player = statics.add(0x198).readPointer();
      if (!player.isNull()) out.player = r2(getPos(compTransform(player, NULL), NULL));
      const arr = self.add(0x78).readPointer();
      if (!arr.isNull()) {
        const n = arr.add(0x18).readU32();
        for (let i = 0; i < n; i++) {
          const go = arr.add(0x20 + i * 8).readPointer();
          out.monsters.push(go.isNull() ? null : monster(go));
        }
      }
    } catch (e) { out.error = String(e); }
    send({ kind: 'snapshot', t: now, data: out });
    if (++count >= 4) hook.detach();
  },
});
send({ kind: 'ready', data: { base: mod.base.toString() } });
