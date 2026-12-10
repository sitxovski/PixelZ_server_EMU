// Trace who hides / destroys the tutorial monsters (Fury Survivor: Pixel Z v1.070, arm64).
// RVAs come from Il2CppDumper output for v1.070 — re-check them for any other build.
'use strict';

const RVA = {
  Object_get_name:            0x3e89c70,
  Component_get_gameObject:   0x3e8326c,
  GameObject_SetActive:       0x3e86594,
  Object_Destroy_t:           0x3e8a1a8,
  Object_Destroy:             0x3e8a1f4,
  UltimatePool_despawn:       0x1b9bc4c,
  V_Monster_destroyMy:        0x29ae530,
  V_Monster_deadNow:          0x29ad3f8,
  V_Monster_OnDisable:        0x2999be0,
  GuideFirst_spawnMonsters:   0x2a3f98c,  // <OnTriggerEnter2D>b__39_1
  GuideFirst_checkMonsterAllDead: 0x2a3d824,
};

function log(kind, data) { send({ kind: kind, t: Date.now(), data: data }); }

function waitForModule(name, cb) {
  const m = Process.findModuleByName(name);
  if (m) { cb(m); return; }
  const id = setInterval(() => {
    const mm = Process.findModuleByName(name);
    if (mm) { clearInterval(id); cb(mm); }
  }, 50);
}

waitForModule('libil2cpp.so', (mod) => {
  const base = mod.base;
  const at = (rva) => base.add(rva);
  const getName = new NativeFunction(at(RVA.Object_get_name), 'pointer', ['pointer', 'pointer']);
  const getGO = new NativeFunction(at(RVA.Component_get_gameObject), 'pointer', ['pointer', 'pointer']);

  function str(p) {
    if (p.isNull()) return null;
    const len = p.add(0x10).readS32();
    return len > 0 ? p.add(0x14).readUtf16String(len) : '';
  }
  function name(obj) {
    try { return obj.isNull() ? '<null>' : str(getName(obj, NULL)); } catch (e) { return '<err ' + e + '>'; }
  }
  function bt(ctx) {
    return Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, 14).map((a) => {
      if (a.compare(mod.base) >= 0 && a.compare(mod.base.add(mod.size)) < 0) return 'il2cpp+0x' + a.sub(mod.base).toString(16);
      const m = Process.findModuleByAddress(a);
      return m ? m.name + '+0x' + a.sub(m.base).toString(16) : a.toString();
    });
  }

  const tracked = new Map();   // GameObject ptr string -> name
  let spawned = false;

  function trackArray(arrPtr, label) {
    if (arrPtr.isNull()) return;
    const n = arrPtr.add(0x18).readU32();
    for (let i = 0; i < n; i++) {
      const go = arrPtr.add(0x20 + i * 8).readPointer();
      if (!go.isNull()) tracked.set(go.toString(), label + '[' + i + '] ' + name(go));
    }
  }

  Interceptor.attach(at(RVA.GuideFirst_spawnMonsters), {
    onEnter(args) {
      const self = args[0];
      trackArray(self.add(0x78).readPointer(), 'firstMonsterArr');
      trackArray(self.add(0x80).readPointer(), 'secondMonsterArr');
      spawned = true;
      log('spawn', { tracked: Array.from(tracked.values()) });
    },
  });

  let lastAllDead = null;
  Interceptor.attach(at(RVA.GuideFirst_checkMonsterAllDead), {
    onLeave(ret) {
      const v = ret.toInt32() & 1;
      if (v !== lastAllDead) { lastAllDead = v; log('checkMonsterAllDead', { result: v }); }
    },
  });

  Interceptor.attach(at(RVA.V_Monster_destroyMy), {
    onEnter(args) {
      const go = getGO(args[0], NULL);
      log('destroyMy', { go: name(go), tracked: tracked.has(go.toString()), isDestroy: args[1].toInt32() & 1,
                         come_from: str(args[2]), isDead: args[0].add(0x9c).readU8(), bt: bt(this.context) });
    },
  });

  Interceptor.attach(at(RVA.V_Monster_deadNow), {
    onEnter(args) { log('deadNow', { go: name(getGO(args[0], NULL)), bt: bt(this.context) }); },
  });

  Interceptor.attach(at(RVA.V_Monster_OnDisable), {
    onEnter(args) {
      if (!spawned) return;
      const go = getGO(args[0], NULL);
      log('V_Monster.OnDisable', { go: name(go), tracked: tracked.has(go.toString()),
                                   isDead: args[0].add(0x9c).readU8(), bt: bt(this.context) });
    },
  });

  Interceptor.attach(at(RVA.UltimatePool_despawn), {
    onEnter(args) {
      if (!spawned) return;
      log('despawn', { go: name(args[0]), tracked: tracked.has(args[0].toString()), bt: bt(this.context) });
    },
  });

  Interceptor.attach(at(RVA.GameObject_SetActive), {
    onEnter(args) {
      if ((args[1].toInt32() & 1) === 0 && tracked.has(args[0].toString()))
        log('SetActive(false)', { go: tracked.get(args[0].toString()), bt: bt(this.context) });
    },
  });

  for (const r of [RVA.Object_Destroy, RVA.Object_Destroy_t]) {
    Interceptor.attach(at(r), {
      onEnter(args) {
        if (tracked.has(args[0].toString()))
          log('Object.Destroy', { go: tracked.get(args[0].toString()), bt: bt(this.context) });
      },
    });
  }

  log('ready', { base: base.toString(), size: mod.size });
});
