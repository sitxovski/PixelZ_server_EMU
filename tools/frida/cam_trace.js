// Test-only: who sets the game camera size (camera zoom hotfix debugging). Logs value changes of
// Camera.set_orthographicSize with caller RVAs, plus ProCamera2D.SetScreenSize / UpdateScreenSize calls.
'use strict';
const RVA = { set_orthographicSize: 0x3e5f9f4, PC2D_SetScreenSize: 0x1ae6dd8, PC2D_UpdateScreenSize: 0x1ae1cd4, DOOrthoSize: 0x2ca0580 };
function waitForModule(name, cb) {
  const m = Process.findModuleByName(name);
  if (m) return cb(m);
  const id = setInterval(() => { const mm = Process.findModuleByName(name); if (mm) { clearInterval(id); cb(mm); } }, 50);
}
waitForModule('libil2cpp.so', (mod) => {
  const rva = (p) => { try { const o = p.sub(mod.base); return (o.compare(ptr(0)) >= 0 && o.compare(ptr(mod.size)) < 0) ? '0x' + o.toString(16) : p.toString(); } catch (e) { return String(p); } };
  const bt = (ctx) => Thread.backtrace(ctx, Backtracer.FUZZY).slice(0, 6).map(rva).join(' < ');
  let last = {};
  Interceptor.attach(mod.base.add(RVA.set_orthographicSize), {
    onEnter(args) {
      const v = this.context.s0;
      const k = args[0].toString();
      if (last[k] !== undefined && Math.abs(last[k] - v) < 0.0001) return;
      const jump = last[k] === undefined ? 0 : Math.abs(last[k] - v);
      last[k] = v;
      if (jump > 0.3 || jump === 0) send({ kind: 'ortho', cam: k, v: v.toFixed(3), lr: rva(this.context.lr), bt: bt(this.context) });
    }
  });
  Interceptor.attach(mod.base.add(RVA.PC2D_SetScreenSize), { onEnter(args) { send({ kind: 'SetScreenSize', v: this.context.s0.toFixed(3), bt: bt(this.context) }); } });
  Interceptor.attach(mod.base.add(RVA.PC2D_UpdateScreenSize), { onEnter(args) { send({ kind: 'UpdateScreenSize', v: this.context.s0.toFixed(3), d: this.context.s1.toFixed(3), bt: bt(this.context) }); } });
  Interceptor.attach(mod.base.add(RVA.DOOrthoSize), { onEnter(args) { send({ kind: 'DOOrthoSize', cam: args[0].toString(), to: this.context.s0.toFixed(3), d: this.context.s1.toFixed(3), bt: bt(this.context) }); } });
  send({ kind: 'ready', base: mod.base.toString() });
});
