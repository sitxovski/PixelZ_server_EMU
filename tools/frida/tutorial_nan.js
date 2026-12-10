// Find who writes NaN into the tutorial monsters' positions (v1.070 RVAs, arm64).
'use strict';

const RVA = {
  Object_get_name: 0x3e89c70, GameObject_get_transform: 0x3e864d8, Component_get_transform: 0x3e83230,
  Transform_get_position: 0x3e8e5c8, GuideFirst_spawnMonsters: 0x2a3f98c, GuideFirst_Update: 0x2a3ca24,
  setters: {
    'Transform.set_position': [0x3e8e668, 3], 'Transform.set_localPosition': [0x3e8e7a0, 3],
    'Transform.Translate': [0x3e8f3e4, 3], 'Transform.Translate(rel)': [0x3e8f2f4, 3],
    'Rigidbody2D.set_position': [0x3ec88a8, 2], 'Rigidbody2D.MovePosition': [0x3ec8970, 2],
    'Rigidbody2D.set_velocity': [0x3ec8b24, 2], 'Rigidbody2D.AddForce': [0x3ec9020, 2],
    'Rigidbody2D.AddForce(mode)': [0x3ec9028, 2],
  },
};
const log = (kind, data) => send({ kind: kind, t: Date.now(), data: data });

function waitForModule(name, cb) {
  const m = Process.findModuleByName(name);
  if (m) return cb(m);
  const id = setInterval(() => { const mm = Process.findModuleByName(name); if (mm) { clearInterval(id); cb(mm); } }, 50);
}

waitForModule('libil2cpp.so', (mod) => {
  const at = (r) => mod.base.add(r);
  const getName = new NativeFunction(at(RVA.Object_get_name), 'pointer', ['pointer', 'pointer']);
  const goTr = new NativeFunction(at(RVA.GameObject_get_transform), 'pointer', ['pointer', 'pointer']);
  const compTr = new NativeFunction(at(RVA.Component_get_transform), 'pointer', ['pointer', 'pointer']);
  const getPos = new NativeFunction(at(RVA.Transform_get_position), ['float', 'float', 'float'], ['pointer', 'pointer']);
  const str = (p) => { if (p.isNull()) return null; const n = p.add(0x10).readS32(); return n > 0 ? p.add(0x14).readUtf16String(n) : ''; };
  const name = (o) => { try { return o.isNull() ? null : str(getName(o, NULL)); } catch (e) { return '?'; } };
  const bt = (ctx) => Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, 16).map((a) =>
    (a.compare(mod.base) >= 0 && a.compare(mod.base.add(mod.size)) < 0) ? 'il2cpp+0x' + a.sub(mod.base).toString(16)
      : (Process.findModuleByAddress(a) || { name: '?' }).name);
  function fregs(ctx, n) {
    const out = [];
    for (let i = 0; i < n; i++) {
      const v = ctx['s' + i];
      out.push(v !== undefined ? v : new Float32Array(ctx['q' + i])[0]);
    }
    return out;
  }

  const trackedGO = new Map();   // GameObject -> name
  const trackedTr = new Map();   // Transform -> name
  let spawned = false, nanSeen = 0;
  const perMonsterMoves = new Map();

  Interceptor.attach(at(RVA.GuideFirst_spawnMonsters), {
    onEnter(args) {
      const arr = args[0].add(0x78).readPointer();
      const n = arr.add(0x18).readU32();
      for (let i = 0; i < n; i++) {
        const go = arr.add(0x20 + i * 8).readPointer();
        if (go.isNull()) continue;
        const nm = name(go);
        trackedGO.set(go.toString(), nm);
        trackedTr.set(goTr(go, NULL).toString(), nm);
      }
      spawned = true;
      log('spawn', { monsters: Array.from(trackedGO.values()) });
    },
  });

  // Rigidbody2D setters: map rigidbody -> transform through Component.get_transform.
  for (const [label, [rva, nf]] of Object.entries(RVA.setters)) {
    const isRb = label.startsWith('Rigidbody2D');
    Interceptor.attach(at(rva), {
      onEnter(args) {
        if (!spawned) return;
        const v = fregs(this.context, nf);
        const bad = v.some((x) => !isFinite(x));
        let who = null;
        try { who = trackedTr.get((isRb ? compTr(args[0], NULL) : args[0]).toString()) || null; } catch (e) { /* */ }
        if (bad && nanSeen < 25) {
          nanSeen++;
          log('NaN-write', { setter: label, value: v, target: who || name(args[0]), bt: bt(this.context) });
        } else if (who) {
          const c = (perMonsterMoves.get(who + label) || 0) + 1;
          perMonsterMoves.set(who + label, c);
          if (c <= 3) log('move', { setter: label, value: v, target: who, bt: bt(this.context).slice(0, 6) });
        }
      },
    });
  }

  let lastCheck = 0, reported = new Set();
  Interceptor.attach(at(RVA.GuideFirst_Update), {
    onEnter() {
      if (!spawned) return;
      const now = Date.now();
      if (now - lastCheck < 100) return;
      lastCheck = now;
      for (const [tr, nm] of trackedTr) {
        if (reported.has(tr)) continue;
        const p = getPos(ptr(tr), NULL);
        if (p.some((x) => !isFinite(x))) { reported.add(tr); log('became-NaN', { monster: nm }); }
      }
    },
  });

  log('ready', { base: mod.base.toString() });
});
