// Test-only: who hides the charge (cash shop) / pass (season) buttons. Hooks hide/showBtnCharge, loadMainMap and
// GameObject.SetActive on the two button objects (pointers read from the V_Gameing_UI_Root instance).
'use strict';
const RVA = { hideBtnCharge: 0x2ba3b08, showBtnCharge: 0x2ba3930, loadMainMap: 0x2c48374, SetActive: 0x3e86594,
              UIRoot_Start: 0x2b5ce20 };
function waitForModule(name, cb) {
  const m = Process.findModuleByName(name);
  if (m) return cb(m);
  const id = setInterval(() => { const mm = Process.findModuleByName(name); if (mm) { clearInterval(id); cb(mm); } }, 50);
}
waitForModule('libil2cpp.so', (mod) => {
  const rva = (p) => { const o = p.sub(mod.base); return (o.compare(ptr(0)) >= 0 && o.compare(ptr(mod.size)) < 0) ? '0x' + o.toString(16) : p.toString(); };
  const bt = (ctx) => Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, 8).map(rva).join(' < ');
  const watch = {};
  function learn(root) {
    try {
      const charge = root.add(0xbd0).readPointer(), normal = root.add(0xbd8).readPointer(), pet = root.add(0xbe0).readPointer(), pass = root.add(0x13d0).readPointer();
      watch[charge.toString()] = 'btnCharge'; watch[normal.toString()] = 'btnChargeNormal'; watch[pet.toString()] = 'btnChargePet'; watch[pass.toString()] = 'passBtn';
    } catch (e) { send({ kind: 'learn-error', e: String(e) }); }
  }
  ['hideBtnCharge', 'showBtnCharge'].forEach((n) => Interceptor.attach(mod.base.add(RVA[n]), {
    onEnter(args) { learn(args[0]); send({ kind: n, bt: bt(this.context) }); } }));
  Interceptor.attach(mod.base.add(RVA.SetActive), { onEnter(args) {
    const w = watch[args[0].toString()];
    if (w) send({ kind: 'SetActive', obj: w, v: args[1].toInt32() & 1, bt: bt(this.context) });
  } });
  Interceptor.attach(mod.base.add(RVA.UIRoot_Start), { onEnter(args) { learn(args[0]); send({ kind: 'UIRoot.Start' }); } });
  send({ kind: 'ready' });
});
