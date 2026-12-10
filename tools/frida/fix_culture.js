// Runtime fix for the "tutorial monsters vanish" soft-lock (v1.070, arm64).
// Root cause: GameDataEditor's MiniJSON parses floats with Double.TryParse(string, out) = current culture.
// On comma-decimal locales (ru-RU, de-DE, ...) every float in the GDE database becomes 0
// (monster moveSpeed 0 -> PolyNavAgent 0/0 -> NaN position). Force CultureInfo.CurrentCulture = Invariant.
'use strict';

const RVA = {
  CultureInfo_get_CurrentCulture: 0x384c328,
  CultureInfo_get_InvariantCulture: 0x384c2c8,
  // NumberFormatInfo.CurrentInfo (used by Double.TryParse) reads Thread.CurrentThread.CurrentCulture directly.
  Thread_get_CurrentCulture: 0x38fafd4,
  // verification only
  GuideFirst_spawnMonsters: 0x2a3f98c, GuideFirst_Update: 0x2a3ca24, GetComponent: 0x2d9df44,
  GOT_GetComponent_V_Monster: 0x42ab9e0, Object_get_name: 0x3e89c70,
};

function waitForModule(name, cb) {
  const m = Process.findModuleByName(name);
  if (m) return cb(m);
  const id = setInterval(() => { const mm = Process.findModuleByName(name); if (mm) { clearInterval(id); cb(mm); } }, 20);
}

waitForModule('libil2cpp.so', (mod) => {
  const at = (r) => mod.base.add(r);
  const invariant = new NativeFunction(at(RVA.CultureInfo_get_InvariantCulture), 'pointer', ['pointer']);
  Interceptor.replace(at(RVA.CultureInfo_get_CurrentCulture),
    new NativeCallback((method) => invariant(NULL), 'pointer', ['pointer']));
  Interceptor.replace(at(RVA.Thread_get_CurrentCulture),
    new NativeCallback((thread, method) => invariant(NULL), 'pointer', ['pointer', 'pointer']));
  send({ kind: 'fix-applied', data: { base: mod.base.toString() } });

  // Verification: 1 s after the tutorial monsters spawn, report their GDE moveSpeed and agent maxSpeed/position.
  const getComp = new NativeFunction(at(RVA.GetComponent), 'pointer', ['pointer', 'pointer']);
  const getName = new NativeFunction(at(RVA.Object_get_name), 'pointer', ['pointer', 'pointer']);
  const str = (p) => { if (p.isNull()) return null; const n = p.add(0x10).readS32(); return n > 0 ? p.add(0x14).readUtf16String(n) : ''; };
  let spawnedAt = 0, reported = false;
  Interceptor.attach(at(RVA.GuideFirst_spawnMonsters), { onEnter() { spawnedAt = Date.now(); } });
  Interceptor.attach(at(RVA.GuideFirst_Update), {
    onEnter(args) {
      if (!spawnedAt || reported || Date.now() - spawnedAt < 1000) return;
      reported = true;
      const mi = at(RVA.GOT_GetComponent_V_Monster).readPointer().readPointer();
      const arr = args[0].add(0x78).readPointer(), n = arr.add(0x18).readU32(), out = [];
      for (let i = 0; i < n; i++) {
        const go = arr.add(0x20 + i * 8).readPointer();
        if (go.isNull()) { out.push(null); continue; }
        const vm = getComp(go, mi), sp = vm.add(0x270).readPointer(), ag = vm.add(0x110).readPointer();
        out.push({ go: str(getName(go, NULL)), gdeMoveSpeed: sp.isNull() ? null : sp.add(0x44).readFloat(),
                   gdeAttackRange: sp.isNull() ? null : sp.add(0x48).readFloat(),
                   agentMaxSpeed: ag.isNull() ? null : ag.add(0x20).readFloat(),
                   velocity: ag.isNull() ? null : [ag.add(0x60).readFloat(), ag.add(0x64).readFloat()] });
      }
      send({ kind: 'verify', data: out });
    },
  });
});
