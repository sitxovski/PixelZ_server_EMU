// Diagnostic: follow one rewarded-ad flow (button -> Load -> AdLoadOver -> Play -> Rewarded/Closed -> reward).
// python tools/frida_trace.py tools/frida/ad_trace.js <log> --attach --pid <pid>
const RVA = {
  'Salary.clickAdViewBtn': 0x2ACA420, 'Salary.AdLoadOver': 0x2ACA55C, 'Salary.TvAdViewOver': 0x2ACA678,
  'Salary.getAdReward': 0x2ACA818, 'GMAT.Load': 0x240A84C, 'GMAT.Play': 0x240A8F8,
  'AD.OnBasedVideoLoaded': 0x20ADE2C, 'AD.OnBasedVideoRewarded': 0x20ADD98, 'AD.OnBasedVideoClosed': 0x20ADBD8,
  'AD.OnBasedVideoFailedToLoad': 0x20ADEDC, 'AD.base.Load': 0x20AD9EC, 'AD.base.Play': 0x20ADB68,
  'Timeline.Plan': 0x20ABEA8, 'Root.view_ad_back_noraml': 0x2B72A6C, 'Root.hideUiLoadingAnim': 0x2B6A7C4,
  'Time.set_timeScale': 0x3E8BC98, 'Leiting.Load': 0x240AC98, 'Leiting.Play': 0x240B008, 'Leiting.ShowADVideo': 0x240B094,
};
const mod = Process.getModuleByName('libil2cpp.so');
for (const [n, rva] of Object.entries(RVA)) {
  Interceptor.attach(mod.base.add(rva), { onEnter(a) {
    const m = { kind: n, a1: a[1].toString() };
    if (n === 'Time.set_timeScale') m.s0 = this.context.s0;
    send(m);
  } });
}
send({ kind: 'ready' });
