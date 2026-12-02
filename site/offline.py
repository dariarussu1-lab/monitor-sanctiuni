"""Tot site-ul într-un singur fișier HTML offline.

Utilizare (după python3 site/build.py):
    python3 site/offline.py public/ OSINT-MD_Registru_offline_AAAA-LL-ZZ.html

Scriptul stă în repository ca să nu se piardă reparațiile: banda „Copie offline” e deasupra paginii
(nu acoperă butoane), iar iconița filei e inclusă în fișier. Are nevoie de Pillow (pip install pillow).
Fiecare pagină e păstrată ca text și afișată într-un cadru; linkurile interne sunt interceptate,
imaginile sunt stocate o singură dată (comprimate), CSS-ul și Cytoscape sunt incluse.
"""
import base64, hashlib, io, json, os, re, sys
from PIL import Image

SRC, OUT = sys.argv[1], sys.argv[2]
MAXW = int(os.environ.get('MAXW', 1100))
Q = int(os.environ.get('Q', 70))
IMG = {}


def b64img(raw, kind, portrait=False):
    """Comprimă imaginea și o salvează o singură dată; întoarce cheia."""
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
        alpha = im.mode in ('RGBA', 'LA', 'P') and ('transparency' in im.info or im.mode in ('RGBA', 'LA'))
        w = 420 if portrait else MAXW
        if im.width > w:
            im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        b = io.BytesIO()
        if alpha:
            im.save(b, 'PNG', optimize=True)
            mime = 'image/png'
            if len(b.getvalue()) > len(raw):
                b = io.BytesIO(raw); mime = 'image/' + kind
        else:
            im.convert('RGB').save(b, 'JPEG', quality=Q, optimize=True, progressive=True)
            mime = 'image/jpeg'
        data = b.getvalue()
    except Exception:
        data, mime = raw, 'image/' + kind
    k = hashlib.sha1(data).hexdigest()[:12]
    IMG[k] = 'data:%s;base64,%s' % (mime, base64.b64encode(data).decode())
    return k


def file_img(path):
    f = os.path.join(SRC, path.lstrip('/'))
    if not os.path.exists(f):
        return None
    ext = os.path.splitext(f)[1].lower().lstrip('.')
    if ext == 'svg':
        data = open(f, 'rb').read(); k = hashlib.sha1(data).hexdigest()[:12]
        IMG[k] = 'data:image/svg+xml;base64,' + base64.b64encode(data).decode(); return k
    return b64img(open(f, 'rb').read(), 'jpeg' if ext == 'jpg' else ext, portrait='portrete' in path)


_fc = {}
def tok_file(path):
    if path not in _fc:
        _fc[path] = file_img(path)
    k = _fc[path]
    return '@@IMG:%s@@' % k if k else path


DATA_RX = re.compile(r'data:image/(png|jpeg|jpg|gif|webp);base64,([A-Za-z0-9+/=]+)')
SRC_RX = re.compile(r'''(<img\b[^>]*?\bsrc=)(["'])(/[^"']+\.(?:png|jpe?g|gif|webp|svg))\2''', re.I)

JSON_RX = re.compile(r'''(")(/(?:portrete|entitati)/[^"']+\.(?:png|jpe?g|webp|svg))\1''')
PAGES = {}
for root, _, files in os.walk(SRC):
    for fn in files:
        if not fn.endswith('.html'):
            continue
        fp = os.path.join(root, fn)
        key = os.path.relpath(fp, SRC).replace(os.sep, '/')
        s = open(fp, encoding='utf-8').read()
        s = DATA_RX.sub(lambda m: '@@IMG:%s@@' % b64img(base64.b64decode(m.group(2)), m.group(1)), s)
        s = SRC_RX.sub(lambda m: m.group(1) + m.group(2) + tok_file(m.group(3)) + m.group(2), s)
        s = JSON_RX.sub(lambda m: m.group(1) + tok_file(m.group(2)) + m.group(1), s)
        s = re.sub(r'<link rel="stylesheet" href="/([a-z0-9_-]+)\.css">', lambda m: '@@CSS:%s@@' % m.group(1), s)
        s = s.replace('<script src="/js/cytoscape.min.js"></script>', '@@CY@@')
        s = s.replace("fetch('/cautare.json')", "Promise.resolve({json:function(){return parent.__CAUT}})")
        s = s.replace("fetch('/conexiuni/date.json')", "Promise.resolve({json:function(){return JSON.parse(JSON.stringify(parent.__CX))}})")
        s = s.replace('location.hash.slice', 'parent.__HASH.slice')
        PAGES[key] = s

cx = json.load(open(os.path.join(SRC, 'conexiuni/date.json')))
for n in cx['noduri']:
    if n.get('img'):
        k = file_img(n['img'])
        n['img'] = '@@IMG:%s@@' % k if k else ''
caut = json.load(open(os.path.join(SRC, 'cautare.json')))
css = {f[:-4]: open(os.path.join(SRC, f), encoding='utf-8').read() for f in os.listdir(SRC) if f.endswith('.css')}
cyjs = open(os.path.join(SRC, 'js/cytoscape.min.js'), encoding='utf-8').read()
FILES = {}
for root, _, files in os.walk(SRC):
    for fn in files:
        if fn.endswith('.xlsx'):
            fp = os.path.join(root, fn)
            FILES[os.path.relpath(fp, SRC).replace(os.sep, '/')] = base64.b64encode(open(fp, 'rb').read()).decode()
TITLE = re.search(r'<title>([^<]*)', PAGES['index.html']).group(1)
_ic = re.search(r'<link rel="icon"[^>]*>', PAGES['index.html'])
ICON = _ic.group(0) if _ic else ''
_href = re.search(r'href="(/[^"]+\.png)"', ICON)
if _href and os.path.exists(os.path.join(SRC, _href.group(1).lstrip('/'))):  # iconița ca fișier: inclusă în copie
    ICON = ICON.replace(_href.group(1), 'data:image/png;base64,' + base64.b64encode(
        open(os.path.join(SRC, _href.group(1).lstrip('/')), 'rb').read()).decode())


def js(o):
    return json.dumps(o, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


SHELL = r'''<!DOCTYPE html>
<html lang="ro"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>%(icon)s
<style>html,body{margin:0;height:100%%;background:#0b1426;font-family:system-ui,sans-serif}
#f{position:fixed;left:0;right:0;bottom:0;top:22px;width:100%%;height:calc(100%% - 22px);border:0;background:#fff}
#off{position:fixed;left:0;right:0;top:0;height:22px;line-height:22px;text-align:center;z-index:9;background:#7c2d12;color:#fff;font:12px system-ui;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none}</style>
</head><body><iframe id="f" title="Registru"></iframe><div id="off">Copie offline · %(date)s · fără login: nu distribuiți</div>
<script>
var IMG=%(img)s;var FILES=%(files)s;var PAGES=%(pages)s;var CSS=%(css)s;var CY=%(cy)s;
function fill(s){return s.replace(/@@IMG:([0-9a-f]{12})@@/g,function(_,k){return IMG[k]||''})}
var __CAUT=%(caut)s;var __CX=JSON.parse(fill(JSON.stringify(%(cx)s)));var __HASH='';
var cur='index.html',F=document.getElementById('f');
function norm(href,base){var u=new URL(href,'http://site.local/'+(base||cur));var p=decodeURIComponent(u.pathname).replace(/^\/+/,'');
 if(p===''||p.slice(-1)==='/')p+='index.html';return {p:p,h:u.hash}}
function go(href,base){var r=norm(href,base);if(!PAGES[r.p]){alert('Pagina nu există în copia offline: '+r.p);return}
 var nh='#/'+r.p+(r.h||'');if(location.hash!==nh)location.hash=nh;else show()}
function dl(p){var b=atob(FILES[p]),u=new Uint8Array(b.length);for(var i=0;i<b.length;i++)u[i]=b.charCodeAt(i);
 var url=URL.createObjectURL(new Blob([u],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}));
 var a=document.createElement('a');a.href=url;a.download=p.split('/').pop();document.body.appendChild(a);a.click();a.remove();setTimeout(function(){URL.revokeObjectURL(url)},4000)}
function hook(w,d){d.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');if(!a)return;var h=a.getAttribute('href');
  if(/^(https?:|mailto:|tel:)/i.test(h)){a.target='_blank';a.rel='noopener';return}
  if(/^(data:|blob:|javascript:)/i.test(h))return;
  var r=norm(h);if(FILES[r.p]){e.preventDefault();dl(r.p);return}if(a.hasAttribute('download'))return;
  e.preventDefault();if(h.charAt(0)==='#'){var t=d.getElementById(decodeURIComponent(h.slice(1)));if(t)t.scrollIntoView();return}go(h)},true);
 w.open=function(u){go(u);return null}}
function show(){var m=location.hash.match(/^#\/([^#]*)(#.*)?$/);var p=m?m[1]:'index.html',h=m&&m[2]?m[2]:'';
 if(!PAGES[p])p='index.html';
 cur=p;__HASH=h;var s=PAGES[p].replace(/@@CSS:([a-z0-9_-]+)@@/g,function(_,k){return '<style>'+(CSS[k]||'')+'</style>'}).replace('@@CY@@',function(){return '<script>'+CY+'<\/script>'});
 s=fill(s);F.onload=function(){var w=F.contentWindow,d=F.contentDocument;try{document.title=d.title||document.title}catch(e){}
  hook(w,d);if(h&&p.indexOf('graf.html')<0){var t=d.getElementById(decodeURIComponent(h.slice(1)));if(t)t.scrollIntoView()}};
 F.srcdoc=s}
window.addEventListener('hashchange',show);show();
</script></body></html>'''

import datetime
html = SHELL % dict(title=TITLE, date=datetime.date.today().strftime('%d.%m.%Y'), icon=ICON, img=js(IMG), files=js(FILES), pages=js(PAGES),
                    css=js(css), cy=js(cyjs), caut=js(caut), cx=js(cx))
open(OUT, 'w', encoding='utf-8').write(html)
print('pagini', len(PAGES), 'imagini', len(IMG), 'MB', round(len(html.encode()) / 1e6, 2))
