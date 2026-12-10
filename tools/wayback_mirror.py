"""Polite, resumable Wayback Machine mirror of a small site (built for furysurvivor.com).

Usage (from repo root, project venv):
  .venv\\Scripts\\python -I tools/wayback_mirror.py plan     <root> <config.json>
  .venv\\Scripts\\python -I tools/wayback_mirror.py download <root> <config.json>
  .venv\\Scripts\\python -I tools/wayback_mirror.py build    <root> <config.json>
  .venv\\Scripts\\python -I tools/wayback_mirror.py index    <root> <config.json> [<config.json> ...]

<root> is the archive folder; every path in the config is relative to it. Config keys:
  host      main host (www. and :80 are ignored), e.g. "furysurvivor.com"
  cdx       CDX listings (output=json) of the host;  ext_cdx: listings of third-party asset hosts to mirror
  raw       folder for raw `id_` bodies;  plan / manifest: bookkeeping json files
  site      folder the browsable mirror is written to ("." = the root itself)
  versions  sub-folder of `site` for older distinct versions;  ext: sub-folder of `site` for third-party assets
  siblings  {"other.host": "its site folder"} — links to a sibling host point to its local mirror, and
            assets missing here fall back to the sibling's copy of the same path
  title     label for the catalogue page

plan:     every status-200 capture grouped by URL; for each (URL, digest) the newest capture is kept.
download: sequential, 2 s delay, exponential backoff on 429/5xx/network errors; existing files are skipped.
build:    gunzips raw bodies, rewrites links to relative paths (work from disk and from any HTTP root);
          the newest digest goes to the main tree, older ones to <versions>/<path>/<timestamp>.<ext>.
index:    writes <versions>/index.html of the first config (catalogue of every page version of all
          configs) and a combined MANIFEST.json at the root.
"""
import gzip
import hashlib
import html as H
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DELAY = 2.0
UA = 'wayback-mirror/1.0 (preservation; low-rate)'
TEXT_MIME = ('text/html', 'text/css', 'application/javascript', 'text/javascript')
HOSTPART_RE = re.compile(r'^(?:https?:)?//(?:www\.)?([^/:?#]+)(?::(?:80|443))?', re.I)


class Cfg:
    def __init__(self, root, fn):
        self.root = os.path.abspath(root)
        c = json.load(open(fn, encoding='utf-8'))
        self.c = c
        self.host = c['host']
        p = lambda k, d=None: os.path.normpath(os.path.join(self.root, c.get(k, d)))  # noqa: E731
        self.cdx = [os.path.join(self.root, f) for f in c.get('cdx', [])]
        self.ext_cdx = [os.path.join(self.root, f) for f in c.get('ext_cdx', [])]
        self.raw = p('raw', '_raw')
        self.plan = p('plan')
        self.manifest = p('manifest')
        self.site = p('site', '.')
        self.versions = c.get('versions', 'versions')
        self.ext = c.get('ext', 'ext')
        self.siblings = {h: os.path.normpath(os.path.join(self.root, d)) for h, d in c.get('siblings', {}).items()}
        self.title = c.get('title', self.host)


def split_url(original):
    """-> (host-without-www, path+query)."""
    m = HOSTPART_RE.match(original)
    return m.group(1).lower(), (original[m.end():] or '/')


def key_of(host, path, main):
    return path if host == main else f'//{host}{path}'


def local_path(key, mime, ext_dir='ext'):
    """Map a plan key (path, or //host/path for third-party assets) to a site-relative file path."""
    prefix = ''
    if key.startswith('//'):
        host, key = split_url(key)
        prefix = f'{ext_dir}/{host}/'
    u = urllib.parse.urlsplit(key)
    p = urllib.parse.unquote(u.path)
    if mime == 'text/html' or p.endswith('/') or p == '':
        p = p.rstrip('/')
        p = (p + '/index.html') if p else 'index.html'
    if u.query and mime == 'text/html':
        h = hashlib.sha1(u.query.encode()).hexdigest()[:8]
        root, ext = os.path.splitext(p)
        p = f'{root}__q{h}{ext}'
    return re.sub(r'[<>:"\\|?*]', '_', prefix + p.lstrip('/'))


def load_rows(files):
    rows = {}
    for fn in files:
        try:
            data = json.load(open(fn, encoding='utf-8'))
        except ValueError:
            continue
        if not data:
            continue
        hdr = data[0]
        for r in data[1:]:
            d = dict(zip(hdr, r))
            rows[(d['timestamp'], d['original'])] = d
    return list(rows.values())


def cmd_plan(cfg):
    groups = {}
    for r in load_rows(cfg.cdx + cfg.ext_cdx):
        if r['statuscode'] != '200':
            continue
        host, path = split_url(r['original'])
        groups.setdefault(key_of(host, path, cfg.host), {}).setdefault(r['digest'], []).append(r)
    plan = []
    for key, digs in sorted(groups.items()):
        if '%3Cbr%3E' in key or '%5Cu003c' in key or 'fbclid=' in key:  # junk URLs from broken links
            continue
        versions = []
        for dg, caps in digs.items():
            caps.sort(key=lambda r: r['timestamp'])
            last = caps[-1]
            versions.append({
                'digest': dg, 'timestamp': last['timestamp'], 'first_seen': caps[0]['timestamp'],
                'captures': len(caps), 'original': last['original'], 'mimetype': last['mimetype'],
                'length': int(last['length'] or 0)})
        versions.sort(key=lambda v: v['timestamp'], reverse=True)
        plan.append({'path': key, 'versions': versions})
    os.makedirs(os.path.dirname(cfg.plan), exist_ok=True)
    json.dump({'host': cfg.host, 'paths': plan}, open(cfg.plan, 'w'), indent=1)
    n = sum(len(p['versions']) for p in plan)
    print(f'{len(plan)} paths, {n} versions to fetch')


def raw_name(v):
    h = hashlib.sha1(v['original'].encode()).hexdigest()[:10]
    return f"{v['timestamp']}_{h}"


def fetch(url, tries=6):
    delay = 5
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504, 520, 522, 524):
                print(f'  HTTP {e.code}, retry in {delay}s', flush=True)
            else:
                raise
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError) as e:
            print(f'  {e!r}, retry in {delay}s', flush=True)
        time.sleep(delay)
        delay = min(delay * 2, 300)
    raise RuntimeError('giving up on ' + url)


def cmd_download(cfg, max_bytes=500 * 2**20):
    plan = json.load(open(cfg.plan))
    os.makedirs(cfg.raw, exist_ok=True)
    todo = [v for p in plan['paths'] for v in p['versions']]
    total = failed = 0
    for i, v in enumerate(todo, 1):
        fn = os.path.join(cfg.raw, raw_name(v))
        if os.path.exists(fn):
            continue
        total += v['length']
        if total > max_bytes:
            print('byte budget exceeded, stopping'); break
        url = f"https://web.archive.org/web/{v['timestamp']}id_/{v['original']}"
        print(f'[{i}/{len(todo)}] {url}', flush=True)
        try:
            data = fetch(url)
        except Exception as e:  # noqa: BLE001 - log and continue, a rerun resumes
            print('  FAILED', e, flush=True)
            failed += 1
            continue
        with open(fn + '.part', 'wb') as f:
            f.write(data)
        os.replace(fn + '.part', fn)
        time.sleep(DELAY)
    print(f'done, {failed} failed')


URL_RE = re.compile(
    r'''(?P<pre>(?:href|src|data-src|data-img|data-original|poster|action)\s*=\s*["']|url\(\s*["']?|video\(\s*["'])'''
    r'''(?P<url>[^"'\s)<>]+)''', re.I)
SKIP_SCHEMES = ('#', 'javascript:', 'data:', 'mailto:', 'tel:', 'about:', '{')


def body(src):
    data = open(src, 'rb').read()
    if data[:2] == b'\x1f\x8b':
        try:
            data = gzip.decompress(data)
        except OSError:
            pass
    return data


def rel(target_abs, here_abs_dir):
    return os.path.relpath(target_abs, here_abs_dir).replace(os.sep, '/')


def cmd_build(cfg):
    plan = json.load(open(cfg.plan))
    main = cfg.host
    mapping, files, taken = {}, [], set()
    for p in plan['paths']:
        for idx, v in enumerate(p['versions']):
            src = os.path.join(cfg.raw, raw_name(v))
            if not os.path.exists(src):
                continue
            lp = local_path(p['path'], v['mimetype'], cfg.ext)
            if idx > 0 or lp in taken:
                root, ext = os.path.splitext(lp)
                lp = f"{cfg.versions}/{root}/{v['timestamp']}{ext or '.bin'}"
            else:
                mapping.setdefault(p['path'], lp)
                mapping.setdefault(p['path'].split('?')[0], lp)
            taken.add(lp)
            files.append({'local': lp, 'path': p['path'], 'src': src, **v})
    fallbacks = set()

    def sibling_target(sib_site, path):
        p = urllib.parse.urlsplit(path).path
        return os.path.join(sib_site, local_path(p, None if os.path.splitext(p)[1] else 'text/html', cfg.ext))

    def resolve(url, here, ts, page_key):
        here_dir = os.path.dirname(os.path.join(cfg.site, here))
        if url.lower().startswith(SKIP_SCHEMES):
            return None
        if not url.startswith(('/', 'http:', 'https:')):
            # relative reference: resolve against the file's original URL (its copy may live elsewhere now)
            base = ('http:' + page_key) if page_key.startswith('//') else f'http://www.{main}{page_key}'
            url = urllib.parse.urljoin(base.split('?')[0], url)
        if url.startswith(('//', 'http:', 'https:')):
            host, path = split_url(url)
            if host in cfg.siblings:
                return rel(sibling_target(cfg.siblings[host], path), here_dir)
            key = key_of(host, path, main)
            if host != main and key.split('?')[0] not in mapping:
                return None  # third-party link we do not mirror: keep as is
        else:
            key = url
        key, _, frag = key.partition('#')
        target = mapping.get(key) or mapping.get(key.split('?')[0]) or mapping.get(key.rstrip('/') or '/')
        if target is None:
            for sib_site in cfg.siblings.values():  # shared asset present in a sibling mirror
                if os.path.splitext(key.split('?')[0])[1]:
                    tgt = sibling_target(sib_site, key)
                    if os.path.exists(tgt):
                        fallbacks.add(key)
                        return rel(tgt, here_dir)
            return f'https://web.archive.org/web/{ts}/http://www.{main}{key}'  # never archived
        return rel(os.path.join(cfg.site, target), here_dir) + ('#' + frag if frag else '')

    for f in files:
        dst = os.path.join(cfg.site, f['local'])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        data = body(f['src'])
        f['sha1'] = hashlib.sha1(data).hexdigest()
        f['size'] = len(data)
        if f['mimetype'] in TEXT_MIME or f['local'].endswith(('.html', '.css', '.js')):
            txt = data.decode('utf-8', 'surrogateescape')

            def sub(m):
                r = resolve(m.group('url'), f['local'], f['timestamp'], f['path'])
                return m.group('pre') + r if r else m.group(0)
            txt = URL_RE.sub(sub, txt)
            if f['local'].endswith('.js') and not f['local'].startswith(cfg.ext + '/'):
                # root-relative asset paths built by site scripts: prefix with the URL the site is served under
                def js_sub(m):
                    p = m.group(2)
                    for d in [cfg.site, *cfg.siblings.values()]:  # own copy first, then a sibling's
                        if os.path.exists(os.path.join(d, p.split('?')[0])):
                            web = '/' + rel(d, cfg.root).strip('.').strip('/')
                            return m.group(1) + (web.rstrip('/') + '/' + p)
                    return m.group(0)
                txt = re.sub(r'''(["'])/(static/[^"']+)''', js_sub, txt)
            data = txt.encode('utf-8', 'surrogateescape')
        open(dst, 'wb').write(data)
    manifest = []
    for f in files:
        m = {k: f[k] for k in ('path', 'original', 'timestamp', 'first_seen', 'captures',
                               'digest', 'mimetype', 'size', 'sha1')}
        m = {'host': main, 'local': rel(os.path.join(cfg.site, f['local']), cfg.root), **m,
             'wayback': f"https://web.archive.org/web/{f['timestamp']}id_/{f['original']}"}
        manifest.append(m)
    os.makedirs(os.path.dirname(cfg.manifest), exist_ok=True)
    json.dump(manifest, open(cfg.manifest, 'w'), indent=1)
    missing = sum(len(p['versions']) for p in plan['paths']) - len(files)
    print(f'{len(files)} files written to {cfg.site}; {missing} planned versions not downloaded')
    if fallbacks:
        print('linked to sibling mirror copies:', ', '.join(sorted(fallbacks)))


def cmd_index(*cfgs):
    out_dir = os.path.join(cfgs[0].site, cfgs[0].versions)
    os.makedirs(out_dir, exist_ok=True)
    parts, combined = [], []
    for cfg in cfgs:
        man = json.load(open(cfg.manifest))
        combined += man
        pages = {}
        for m in man:
            if m['mimetype'] == 'text/html':
                pages.setdefault(m['path'], []).append(m)
        rows = []
        for path in sorted(pages):
            vs = sorted(pages[path], key=lambda m: m['timestamp'], reverse=True)
            links = ' · '.join(
                f'<a href="{H.escape(rel(os.path.join(cfg.root, m["local"]), out_dir))}">'
                f'{m["timestamp"][:4]}-{m["timestamp"][4:6]}-{m["timestamp"][6:8]}</a>'
                f'<small> (from {m["first_seen"][:8]}, {m["captures"]}×)</small>' for m in vs)
            rows.append(f'<tr><td><code>{H.escape(path)}</code></td><td>{links}</td></tr>')
        home = H.escape(rel(os.path.join(cfg.site, 'index.html'), out_dir))
        parts.append(f'<h2><a href="{home}">{H.escape(cfg.title)}</a></h2><p>{len(man)} files, {len(pages)} pages. '
                     f'Newest version first; each link is a distinct archived content version.</p>'
                     f'<table>{"".join(rows)}</table>')
    page = f'''<!doctype html><html><head><meta charset="utf-8"><title>Website archive</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1100px;margin:0 auto;padding:16px;background:#fff;color:#222}}
table{{border-collapse:collapse;width:100%}}td{{border-top:1px solid #ddd;padding:4px 8px;vertical-align:top}}
small{{color:#777}}code{{word-break:break-all}}</style></head><body>
<h1>Fury Survivor: Pixel Z — official website archive</h1>
<p>Offline mirror rebuilt from Internet Archive Wayback Machine captures (raw <code>id_</code> originals, links
rewritten). Assets that were never archived still point to web.archive.org.</p>
{"".join(parts)}</body></html>'''
    open(os.path.join(out_dir, 'index.html'), 'w', encoding='utf-8').write(page)
    json.dump(combined, open(os.path.join(cfgs[0].root, 'MANIFEST.json'), 'w'), indent=1)
    print('catalogue and MANIFEST.json written')


if __name__ == '__main__':
    cmd, root, *confs = sys.argv[1:]
    cfgs = [Cfg(root, c) for c in confs]
    if cmd == 'index':
        cmd_index(*cfgs)
    else:
        {'plan': cmd_plan, 'download': cmd_download, 'build': cmd_build}[cmd](cfgs[0])
