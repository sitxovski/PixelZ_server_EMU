// Plaintext logger for the game's own HTTP API (v1.070 arm64 RVAs).
// Stack: MyHttpUtil.* -> ServerService.request(method, dict) -> Request.send(url, dict)
//   -> body "k=v&...&token=..." -> AESEncryption.AESEncrypt(plain, keyIdx) -> base64 -> BestHTTP POST
//   -> Request.<>c__DisplayClass4_0.<send>b__0(req, res) -> AESEncryption.AESDecrypt(cipher, keyIdx) -> JSON.
// Every event is sent as JSON; raw bodies travel as binary attachments (frida_trace.py stores them as body_b64).
'use strict';

const RVA = {
  Request_send: 0x209a144,
  Request_onFinished: 0x209b1c4,
  AESEncrypt: 0x24079d0,
  AESDecrypt: 0x2407c70,
  CreateMD5: 0x209ae20,
  HTTPRequest_Send: 0x1d8e300,
  HTTPRequest_AddHeader: 0x1d8c968,
  HTTPRequest_get_Uri: 0x1d8b8e0,
  HTTPRequest_get_MethodType: 0x1d8b8f0,
  HTTPRequest_get_RawData: 0x1d8b900,
  HTTPResponse_get_Data: 0x1d8ed10,
  HTTPResponse_get_StatusCode: 0x1d8ec80,
  Uri_ToString: 0x3d1081c,
};
const METHODS = ['GET', 'HEAD', 'POST', 'PUT', 'DELETE', 'PATCH', 'MERGE', 'OPTIONS', 'CONNECT'];

let seq = 0;
function ev(kind, data, bytes) { send({ kind: kind, seq: ++seq, t: Date.now(), tid: Process.getCurrentThreadId(), data: data }, bytes || null); }

function waitForModule(name, cb) {
  const m = Process.findModuleByName(name);
  if (m) return cb(m);
  const id = setInterval(() => { const mm = Process.findModuleByName(name); if (mm) { clearInterval(id); cb(mm); } }, 20);
}

waitForModule('libil2cpp.so', (mod) => {
  const at = (r) => mod.base.add(r);
  const fn = (r, ret, args) => new NativeFunction(at(r), ret, args);
  const getUri = fn(RVA.HTTPRequest_get_Uri, 'pointer', ['pointer', 'pointer']);
  const getMethod = fn(RVA.HTTPRequest_get_MethodType, 'uint8', ['pointer', 'pointer']);
  const getRaw = fn(RVA.HTTPRequest_get_RawData, 'pointer', ['pointer', 'pointer']);
  const getData = fn(RVA.HTTPResponse_get_Data, 'pointer', ['pointer', 'pointer']);
  const getStatus = fn(RVA.HTTPResponse_get_StatusCode, 'int', ['pointer', 'pointer']);
  const uriStr = fn(RVA.Uri_ToString, 'pointer', ['pointer', 'pointer']);

  const str = (p) => { if (p.isNull()) return null; const n = p.add(0x10).readS32(); return n > 0 ? p.add(0x14).readUtf16String(n) : ''; };
  const bytes = (arr) => (arr.isNull() ? null : arr.add(0x20).readByteArray(arr.add(0x18).readU32()));
  const safe = (f) => { try { return f(); } catch (e) { return '<err ' + e + '>'; } };
  const reqInfo = (req) => ({ url: safe(() => str(uriStr(getUri(req, NULL), NULL))),
                              method: safe(() => METHODS[getMethod(req, NULL)] || getMethod(req, NULL)) });

  // Static keys of AESEncryption via the il2cpp reflection API (once).
  let keysDumped = false;
  function dumpKeys() {
    if (keysDumped) return;
    keysDumped = true;
    try {
      const x = (n, r, a) => new NativeFunction(mod.findExportByName(n), r, a);
      const domain = x('il2cpp_domain_get', 'pointer', [])();
      const sizeP = Memory.alloc(8);
      const asms = x('il2cpp_domain_get_assemblies', 'pointer', ['pointer', 'pointer'])(domain, sizeP);
      const getImage = x('il2cpp_assembly_get_image', 'pointer', ['pointer']);
      const fromName = x('il2cpp_class_from_name', 'pointer', ['pointer', 'pointer', 'pointer']);
      const getField = x('il2cpp_class_get_field_from_name', 'pointer', ['pointer', 'pointer']);
      const staticGet = x('il2cpp_field_static_get_value', 'void', ['pointer', 'pointer']);
      let klass = NULL;
      for (let i = 0; i < sizeP.readU32() && klass.isNull(); i++)
        klass = fromName(getImage(asms.add(i * 8).readPointer()), Memory.allocUtf8String(''), Memory.allocUtf8String('AESEncryption'));
      const out = Memory.alloc(8);
      staticGet(getField(klass, Memory.allocUtf8String('keyArr')), out);
      const arr = out.readPointer(), keys = [];
      for (let i = 0; i < arr.add(0x18).readU32(); i++) keys.push(str(arr.add(0x20 + i * 8).readPointer()));
      staticGet(getField(klass, Memory.allocUtf8String('iv_key')), out);
      ev('aes_keys', { keyArr: keys, iv_key: str(out.readPointer()) });
    } catch (e) { ev('aes_keys', { error: String(e) }); }
  }

  Interceptor.attach(at(RVA.Request_send), {
    onEnter(args) { ev('api_call', { url: str(args[0]) }); },
  });
  Interceptor.attach(at(RVA.AESEncrypt), {
    onEnter(args) { dumpKeys(); this.plain = str(args[0]); this.k = args[1].toInt32(); },
    onLeave(ret) { ev('aes_encrypt', { keyIdx: this.k, plain: this.plain }, bytes(ret)); },
  });
  Interceptor.attach(at(RVA.AESDecrypt), {
    onEnter(args) { this.k = args[1].toInt32(); this.cin = bytes(args[0]); },
    onLeave(ret) {
      const n = ret.isNull() ? 0 : ret.add(0x18).readU32();
      let text = null;
      try { text = n ? ret.add(0x20).readUtf8String(n) : null; } catch (e) { text = '<binary>'; }
      ev('aes_decrypt', { keyIdx: this.k, plain: text, plain_len: n }, this.cin);
    },
  });
  Interceptor.attach(at(RVA.CreateMD5), {
    onEnter(args) { this.in = str(args[0]); },
    onLeave(ret) { ev('md5', { input: this.in, output: str(ret) }); },
  });
  Interceptor.attach(at(RVA.HTTPRequest_AddHeader), {
    onEnter(args) { ev('header', { name: str(args[1]), value: str(args[2]), req: args[0].toString() }); },
  });
  Interceptor.attach(at(RVA.HTTPRequest_Send), {
    onEnter(args) { const r = reqInfo(args[0]); r.req = args[0].toString(); ev('http_send', r, safe(() => bytes(getRaw(args[0], NULL)))); },
  });
  Interceptor.attach(at(RVA.Request_onFinished), {
    onEnter(args) {
      const req = args[1], res = args[2];
      const r = reqInfo(req);
      r.req = req.toString();
      r.status = res.isNull() ? null : safe(() => getStatus(res, NULL));
      ev('http_response', r, res.isNull() ? null : safe(() => bytes(getData(res, NULL))));
    },
  });
  ev('ready', { base: mod.base.toString() });
});
