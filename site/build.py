#!/usr/bin/env python3
"""Construiește site-ul privat al registrului în folderul public/.

    python3 site/build.py

Citește:
    site/continut/        fișele și paginile extrase din registru (vezi extrage_registru.py)
    site/setari.json      opțiuni (ex. "portrete": true/false)
    data/persons/*.json   datele fiecărei persoane
    data/mentiuni/*.json  mențiunile găsite de monitorizare (se actualizează singure)
    data/rapoarte/*.md    sumarele lunare
    data/persoane_auto.json
Doar biblioteca standard Python. Cloudflare Pages îl rulează la fiecare modificare din repository.
"""
import datetime as dt
import glob
import html
import json
import os
import re
import shutil
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
CONT = os.path.join(SITE, "continut")
DATA = os.path.join(ROOT, "data")
OUT = os.path.join(ROOT, "public")
E = html.escape


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def write(rel, text):
    path = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def now_chisinau():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Chisinau"))
    except Exception:  # fără baza de fusuri orare: aproximăm ora de iarnă
        return dt.datetime.now(dt.timezone(dt.timedelta(hours=2)))


def fmt_date(iso):
    try:
        return dt.date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").lower()
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9а-я]+", " ", s).strip()


def initials(name):
    return "".join(w[0] for w in name.split()[:2]).upper()


def domain(url):
    m = re.match(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1) if m else url


# ---------------------------------------------------------------- date

SET = load(os.path.join(SITE, "setari.json"), {}) or {}
PORTRETE = bool(SET.get("portrete", False))
TITLU = SET.get("titlu", "Registrul sancțiunilor RM 2026")
ADRESA = SET.get("adresa", "https://monitor-sanctiuni.pages.dev").rstrip("/")
TITLU_FILA = SET.get("titlu_fila", "")  # textul din fila browserului, același pe toate paginile
EXCEL = "/registru/OSINT-MD_Registru.xlsx"  # regenerat la fiecare construire a site-ului

CATALOG = load(os.path.join(CONT, "meta.json"), [])
PERS = {}
CX = {}   # conexiunile (completate de build_conexiuni)
ENT = {}  # site/entitati.json
for f in glob.glob(os.path.join(DATA, "persons", "*.json")):
    p = load(f, {})
    if p.get("id"):
        PERS[p["id"]] = p


def mentions(pid):
    """Mențiunile unei persoane, fără repetări (același link sau același titlu în aceeași zi)."""
    seen, out = set(), []
    for x in sorted(load(os.path.join(DATA, "mentiuni", pid + ".json"), []) or [],
                    key=lambda x: x.get("data", ""), reverse=True):
        k1 = x.get("link")
        k2 = (x.get("data", "")[:10], norm(x.get("titlu"))[:80])
        if k1 in seen or k2 in seen:
            continue
        seen.update([k1, k2])
        out.append(x)
    return out


MENT = {c["id"]: mentions(c["id"]) for c in CATALOG}
AZI = now_chisinau()
LIMITA30 = (AZI.date() - dt.timedelta(days=30)).isoformat()


def count30(pid):
    return sum(1 for x in MENT[pid] if x.get("data", "") >= LIMITA30)


# ---------------------------------------------------------------- aspect

CSS = """
:root{--bg:#eef3f9;--card:#fff;--ink:#1d2f45;--muted:#5b6f86;--line:#d6e1ee;--brand:#142f50;--accent:#1458a4;--chip:#e3ecf7;--warn:#fff6e0;--warnline:#e8c766}
@media (prefers-color-scheme:dark){:root{--bg:#0f1824;--card:#16233a;--ink:#e3ebf5;--muted:#9db0c8;--line:#26395a;--brand:#0b1a2d;--accent:#7fb3f5;--chip:#1f3150;--warn:#2b2614;--warnline:#6e5a1e}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 system-ui,-apple-system,Segoe UI,sans-serif}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
header.top{background:var(--brand);color:#fff;padding:14px 16px}
header.top .wrap{display:flex;flex-wrap:wrap;align-items:center;gap:8px 20px}
header.top .brand{font-weight:750;letter-spacing:.4px;color:#fff}
header.top .priv{font-size:12px;background:#ffffff22;border-radius:20px;padding:2px 10px}
nav.menu{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:14px}nav.menu a{color:#cfe0f3}nav.menu a.xl{background:#15803d;color:#fff;border-radius:6px;padding:0 8px}
.wrap{max-width:1120px;margin:0 auto;padding:0 16px}main.wrap{padding-top:22px;padding-bottom:40px}
h1{font-size:26px;line-height:1.25;margin:0 0 6px}h2{font-size:19px;margin:28px 0 10px}
.muted{color:var(--muted)}.small{font-size:13px}
.note{background:var(--warn);border:1px solid var(--warnline);border-radius:10px;padding:10px 14px;font-size:14px;margin:14px 0}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0}.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 16px;min-width:140px}
.stat b{display:block;font-size:22px}
.tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:14px 0}
input[type=search],select{font:inherit;padding:9px 12px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink)}
input[type=search]{flex:1;min-width:220px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px;display:flex;gap:12px;color:inherit}
.card:hover{text-decoration:none;border-color:var(--accent)}
.av{width:56px;height:56px;border-radius:12px;flex:none;object-fit:cover;object-position:50% 25%;background:var(--chip);display:flex;align-items:center;justify-content:center;font-weight:700;color:var(--muted)}
.av.big{width:120px;height:120px;font-size:30px}
.card h3{margin:0;font-size:16px}.card p{margin:4px 0 0;font-size:13px;color:var(--muted)}
.chip{display:inline-block;background:var(--chip);border-radius:20px;padding:1px 9px;font-size:12px;margin:4px 4px 0 0}
.chip.hot{background:#d9480f;color:#fff}
.head{display:flex;gap:18px;align-items:flex-start;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px}
.head .info{flex:1;min-width:240px}
dl.facts{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:10px 0 0;font-size:14px}dl.facts dt{color:var(--muted)}dl.facts dd{margin:0}
.btn{display:inline-block;background:var(--accent);color:#fff;border-radius:10px;padding:8px 14px;font-weight:600;margin:12px 8px 0 0}
.btn.alt{background:var(--chip);color:var(--ink)}.btn:hover{text-decoration:none;opacity:.9}
ul.news{list-style:none;padding:0;margin:0;background:var(--card);border:1px solid var(--line);border-radius:14px}
ul.news li{padding:10px 14px;border-top:1px solid var(--line)}ul.news li:first-child{border-top:0}
ul.news .meta{font-size:12.5px;color:var(--muted)}
.prose{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:6px 18px}
.prose p{margin:12px 0}.prose h3{margin:18px 0 6px;font-size:16px}
ul.plain{padding-left:20px}ul.plain li{margin:4px 0;word-break:break-word}
footer{border-top:1px solid var(--line);color:var(--muted);font-size:13px;padding:18px 0 30px}
.hidden{display:none!important}
@media (max-width:560px){h1{font-size:22px}.av.big{width:88px;height:88px}}
"""

NAV = [("/", "Persoane"), ("/conexiuni/", "Conexiuni"), ("/stiri.html", "Știri"), ("/rapoarte/", "Sumare lunare"),
       ("/registru/raport.html", "Raport"), ("/registru/acte.html", "Acte normative"),
       ("/registru/evenimente.html", "Evenimente"), ("/registru/surse.html", "Surse"), (EXCEL, "⬇ Excel")]

DISCLAIMER = ("Persoanele fără condamnare definitivă sunt prezumate nevinovate; acolo unde nu există "
              "o hotărâre definitivă, faptele sunt prezentate ca acuzații. Apariția unui nume într-o "
              "publicație nu confirmă conținutul acesteia.")


def page(title, body, desc=""):
    nav = "".join('<a href="%s"%s>%s</a>' % (h, ' class="xl" download' if h == EXCEL else "", E(t)) for h, t in NAV)
    return ("<!doctype html><html lang=\"ro\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"robots\" content=\"noindex,nofollow\">"
            "<title>%s · %s</title><meta name=\"description\" content=\"%s\">"
            "<link rel=\"stylesheet\" href=\"/stil.css\"></head><body>"
            "<header class=\"top\"><div class=\"wrap\"><a class=\"brand\" href=\"/\">%s</a>"
            "<span class=\"priv\">privat</span><nav class=\"menu\">%s</nav></div></header>"
            "<main class=\"wrap\">%s</main>"
            "<footer><div class=\"wrap\">%s<br>Actualizat: %s (ora Chișinăului). "
            "Pagină privată, nu o distribui.</div></footer></body></html>"
            ) % (E(title), E(TITLU), E(desc), E(TITLU), nav, body, E(DISCLAIMER),
                 AZI.strftime("%d.%m.%Y %H:%M"))


def avatar(c, big=False):
    cls = "av big" if big else "av"
    if PORTRETE and c.get("portret"):
        poz = (SET.get("incadrare") or {}).get(c["id"])
        style = ' style="object-position:%s"' % E(poz) if poz else ""
        return '<img class="%s" src="/portrete/%s" alt="%s" loading="lazy"%s>' % (cls, E(c["portret"]), E(c["nume"]), style)
    return '<span class="%s" aria-hidden="true">%s</span>' % (cls, E(initials(c["nume"])))


def news_item(x, show_person=None):
    prim = [u for u in (x.get("sursa_primara") or []) if u and u != x.get("link")]
    extra = ""
    if prim:
        extra = " · sursa primară: " + ", ".join('<a href="%s" rel="noopener">%s</a>' % (E(u), E(domain(u))) for u in prim)
    who = ""
    if show_person:
        who = " · " + ", ".join('<a href="/persoane/%s/">%s</a>' % (pid, E(n)) for pid, n in show_person)
    return ('<li><a href="%s" rel="noopener" target="_blank">%s</a><div class="meta">%s · %s%s%s</div></li>'
            % (E(x.get("link", "")), E(x.get("titlu", "")), fmt_date(x.get("data", "")),
               E(x.get("publicatie", "")), extra, who))


# ---------------------------------------------------------------- pagini

def build_index():
    cats = sorted({c["categorie"] for c in CATALOG if c["categorie"]})
    cards = []
    for i, c in enumerate(sorted(CATALOG, key=lambda c: c["n"]), 1):
        n30 = count30(c["id"])
        last = MENT[c["id"]][0]["data"] if MENT[c["id"]] else ""
        p = PERS.get(c["id"], {})
        hay = norm(" ".join([c["nume"], c["categorie"], c["rezumat"]] + p.get("variants", [])))
        chips = '<span class="chip">%s</span>' % E(c["categorie"])
        if n30:
            chips += '<span class="chip%s" title="articole din presă care o menționează; același subiect poate apărea în mai multe articole">%d articole / 30 zile</span>' % (" hot" if n30 >= 10 else "", n30)
        cards.append(
            '<a class="card" href="/persoane/%s/" data-n="%d" data-hot="%d" data-id="%s" data-cat="%s" data-text="%s">%s'
            '<div><h3>%02d. %s</h3><p>%s</p>%s%s</div></a>'
            % (c["id"], i, n30, c["id"], E(c["categorie"]), E(hay), avatar(c), i, E(c["nume"]), E(c["rezumat"]), chips,
               '<p>Ultima mențiune: %s</p>' % fmt_date(last) if last else ""))
    total30 = len({x["link"] for pid in MENT for x in MENT[pid] if x.get("data", "") >= LIMITA30})
    latest = all_news()[:8]
    auto = load(os.path.join(DATA, "persoane_auto.json"), {}) or {}
    rapoarte = reports()
    body = ['<h1>Persoane sancționate · Republica Moldova 2026</h1>'
            '<p class="muted">Registrul OSINT 2026 (%d fișe), completat automat cu mențiunile găsite de monitorizare.</p>' % len(CATALOG),
            '<div class="stats"><div class="stat"><b>%d</b>persoane</div><div class="stat"><b>%d</b>articole în presă în ultimele 30 de zile</div>'
            '<div class="stat"><b>%d</b>persoane menționate în 30 de zile</div></div>'
            % (len(CATALOG), total30, sum(1 for c in CATALOG if count30(c["id"]))),
            '<div class="tools"><input type="search" id="q" placeholder="Caută un nume, o firmă, un act… (și în textul fișelor)">'
            '<select id="cat"><option value="">Toate categoriile</option>%s</select>'
            '<select id="ord"><option value="n">Ordinea din registru</option><option value="hot">Cele mai menționate</option></select></div>'
            % "".join('<option>%s</option>' % E(c) for c in cats),
            '<p id="info" class="muted small"></p><div class="grid" id="grid">%s</div>' % "".join(cards)]
    if latest:
        body.append('<h2>Ultimele știri</h2><ul class="news">%s</ul><p><a href="/stiri.html">Toate știrile →</a></p>'
                    % "".join(news_item(x, ps) for x, ps in latest))
    if rapoarte:
        r = rapoarte[0]
        body.append('<h2>Ultimul sumar</h2><p><a href="/rapoarte/%s.html">%s</a> · <a href="/rapoarte/">toate sumarele</a></p>'
                    % (r["slug"], E(r["titlu"])))
    if auto.get("propuse"):
        body.append('<h2>Persoane propuse de monitorizare</h2><p class="muted small">Găsite automat în presă, '
                    'încă neaprobate (se aprobă în <code>data/persoane_auto.json</code>).</p><ul class="plain">%s</ul>'
                    % "".join("<li>%s</li>" % E(p if isinstance(p, str) else p.get("nume") or p.get("name") or json.dumps(p, ensure_ascii=False))
                              for p in auto["propuse"]))
    body.append("<script>%s</script>" % INDEX_JS)
    write("index.html", page("Persoane", "".join(body), "Catalogul persoanelor sancționate"))


INDEX_JS = r"""
(function(){var q=document.getElementById('q'),cat=document.getElementById('cat'),ord=document.getElementById('ord'),
grid=document.getElementById('grid'),info=document.getElementById('info'),cards=[].slice.call(grid.children),full=null,loading=false;
function norm(s){return (s||'').normalize('NFKD').replace(/[̀-ͯ]/g,'').toLowerCase()}
function run(){var t=norm(q.value.trim()),c=cat.value,shown=0,inText=0;
 if(t.length>2&&!full&&!loading){loading=true;fetch('/cautare.json').then(function(r){return r.json()}).then(function(j){full={};for(var k in j)full[k]=norm(j[k]);run()})}
 cards.forEach(function(el){var ok=(!c||el.dataset.cat===c),hit=!t||el.dataset.text.indexOf(t)>=0;
  if(!hit&&t.length>2&&full&&full[el.dataset.id]&&full[el.dataset.id].indexOf(t)>=0){hit=true;inText++}
  ok=ok&&hit;el.classList.toggle('hidden',!ok);if(ok)shown++});
 info.textContent=(t||c)?(shown+' rezultate'+(inText?' ('+inText+' găsite în textul fișelor)':'')):'';}
function sort(){var k=ord.value;cards.sort(function(a,b){return k==='hot'?(b.dataset.hot-a.dataset.hot)||(a.dataset.n-b.dataset.n):a.dataset.n-b.dataset.n});
 cards.forEach(function(el){grid.appendChild(el)})}
q.addEventListener('input',run);cat.addEventListener('change',run);ord.addEventListener('change',sort);})();
"""


# Registre de firme (versiuni gratuite): linkuri de căutare deschise de browserul utilizatoarei.
# Datele nu se descarcă automat: site-urile nu permit acces automat, iar versiunile gratuite cer deschidere manuală.
def _q(s):
    from urllib.parse import quote_plus
    return quote_plus(s)


def registre(lat, ru=None, persoana=False):
    """Linkuri de căutare: rusprofile.ru și list-org.com (Rusia, cu numele în rusă), infodebit.md (R. Moldova), northdata.com (UE, Regatul Unit)."""
    out = []
    if ru:
        out.append(("rusprofile.ru", "https://www.rusprofile.ru/search?query=%s" % _q(ru)))
        out.append(("list-org.com", "https://www.list-org.com/search?type=%s&val=%s" % ("boss" if persoana else "name", _q(ru))))
    if not persoana:
        out.append(("infodebit.md", "https://infodebit.md/company/advanced?keyword=%s" % _q(lat)))
    out.append(("northdata.com", "https://www.northdata.com/%s" % _q(lat)))
    return " · ".join('<a href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (E(u), n) for n, u in out)


def ent_cautare(e):
    lat = e.get("cautare") or re.sub(r"\s*\(.*?\)", "", e["nume"]).split(" / ")[0].strip()
    return lat, e.get("cautare_ru")


def build_person(i, c):
    pid, p = c["id"], PERS.get(c["id"], {})
    ms = MENT[pid]
    facts = [("ID", "%02d" % i), ("Categorie", c["categorie"])]
    if p.get("birth_date"):
        facts.append(("Data nașterii", p["birth_date"]))
    if p.get("citizenship"):
        facts.append(("Cetățenie", p["citizenship"]))
    if p.get("variants"):
        facts.append(("Variante ale numelui", ", ".join(p["variants"])))
    if p.get("registry_edition"):
        facts.append(("Ediția registrului", p["registry_edition"]))
    dl = "".join("<dt>%s</dt><dd>%s</dd>" % (E(a), E(b)) for a, b in facts)
    body = ['<p class="small"><a href="/">← Toate persoanele</a></p>',
            '<div class="head">%s<div class="info"><h1>%s</h1><p>%s</p><dl class="facts">%s</dl>'
            '<a class="btn" href="/fise/%s.html">Deschide fișa completă</a>'
            '<a class="btn alt" href="#stiri">Mențiuni în presă (%d)</a></div></div>'
            % (avatar(c, True), E(c["nume"]), E(c["rezumat"]), dl, pid, len(ms)),
            '<div class="note">%s</div>' % E(DISCLAIMER),
            '<h2 id="stiri">Mențiuni în presă</h2>']
    if ms:
        body.append('<p class="muted small">Găsite automat de monitorizare; %d în ultimele 30 de zile.</p>' % count30(pid))
        body.append('<ul class="news">%s</ul>' % "".join(news_item(x) for x in ms[:150]))
        if len(ms) > 150:
            body.append('<p class="muted small">Afișate cele mai recente 150 din %d.</p>' % len(ms))
    else:
        body.append('<p class="muted">Monitorizarea nu a găsit încă mențiuni pentru această persoană.</p>')
    ru = next((v for v in p.get("variants", []) if re.search("[а-яА-Я]", v)), None)
    rows = ['<li><b>%s</b> (persoană): %s</li>' % (E(c["nume"]), registre(c["nume"], ru, persoana=True))]
    ents = {e["id"]: e for e in ENT.get("entitati", [])}
    seen = set()
    for l in CX.get("legaturi", []):
        if l["s"] == pid and ents.get(l["t"], {}).get("tip") == "juridica" and l["t"] not in seen:
            seen.add(l["t"])
            e = ents[l["t"]]
            rows.append('<li><b>%s</b>%s: %s</li>' % (E(e["nume"]), "" if l.get("d") else ' <span class="muted">(legătură indirectă)</span>', registre(*ent_cautare(e))))
    body.append('<h2>Verificare în registre de firme</h2><p class="muted small">Căutări gata făcute în versiunile gratuite ale '
                'rusprofile.ru, list-org.com, infodebit.md și northdata.com, pentru persoană și pentru firmele legate de ea în fișă. '
                'Se deschid în pagină nouă; rezultatele trebuie verificate (pot exista omonimi).</p><ul class="plain">%s</ul>' % "".join(rows))
    if p.get("sources"):
        body.append('<h2>Surse oficiale și documente citate în fișă</h2><ul class="plain">%s</ul>'
                    % "".join('<li><a href="%s" rel="noopener" target="_blank">%s</a></li>' % (E(u), E(u)) for u in p["sources"]))
    write("persoane/%s/index.html" % pid, page(c["nume"], "".join(body), c["rezumat"]))


BAR = ('<div style="position:sticky;top:0;z-index:99;background:#142f50;color:#fff;font:14px system-ui,sans-serif;'
       'padding:8px 16px;display:flex;gap:16px;flex-wrap:wrap"><a style="color:#fff!important" href="/">← %s</a>%s</div>')


def build_fisa(c):
    src = os.path.join(CONT, "fise", c["id"] + ".html")
    with open(src, encoding="utf-8") as fh:
        doc = fh.read()
    if not PORTRETE:
        doc = re.sub(r'<img data-portret[^>]*>',
                     '<div style="width:140px;height:140px;border-radius:12px;background:#dfe8f3;display:flex;'
                     'align-items:center;justify-content:center;font:700 36px system-ui;color:#5b6f86">%s</div>'
                     % E(initials(c["nume"])), doc, count=1)
    bar = BAR % (E(TITLU), '<a style="color:#cfe0f3!important" href="/persoane/%s/">Pagina persoanei și știrile recente</a>' % c["id"])
    doc = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + bar, doc, count=1)
    doc = doc.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">', 1)
    write("fise/%s.html" % c["id"], doc)


def all_news():
    """Toate știrile, o singură dată fiecare, cu persoanele menționate."""
    by = {}
    names = {c["id"]: c["nume"] for c in CATALOG}
    for pid, ms in MENT.items():
        for x in ms:
            k = x.get("link")
            if k not in by:
                by[k] = (x, [])
            by[k][1].append((pid, names[pid]))
    seen, out = set(), []
    for x, ps in sorted(by.values(), key=lambda t: t[0].get("data", ""), reverse=True):
        k = (x.get("data", "")[:10], norm(x.get("titlu"))[:80])
        if k in seen:
            continue
        seen.add(k)
        out.append((x, ps))
    return out


def build_news():
    news = all_news()
    limit = (AZI.date() - dt.timedelta(days=90)).isoformat()
    news = [t for t in news if t[0].get("data", "") >= limit]
    opts = "".join('<option value="%s">%s</option>' % (c["id"], E(c["nume"])) for c in sorted(CATALOG, key=lambda c: c["nume"]))
    groups, cur = [], None
    for x, ps in news:
        d = x.get("data", "")[:10]
        if d != cur:
            if cur:
                groups.append("</ul>")
            groups.append('<h2>%s</h2><ul class="news">' % fmt_date(d))
            cur = d
        groups.append(news_item(x, ps).replace("<li>", '<li data-p="%s">' % " ".join(p for p, _ in ps), 1))
    if cur:
        groups.append("</ul>")
    body = ('<h1>Știri din ultimele 90 de zile</h1><p class="muted">%d articole găsite de monitorizare, fiecare o singură dată.</p>'
            '<div class="tools"><select id="p"><option value="">Toate persoanele</option>%s</select></div>%s'
            '<script>document.getElementById("p").addEventListener("change",function(){var v=this.value;'
            'document.querySelectorAll("li[data-p]").forEach(function(li){li.classList.toggle("hidden",!!v&&(" "+li.dataset.p+" ").indexOf(" "+v+" ")<0)});'
            'document.querySelectorAll("main h2").forEach(function(h){var ul=h.nextElementSibling;'
            'h.classList.toggle("hidden",!ul.querySelector("li:not(.hidden)"))})});</script>'
            % (len(news), opts, "".join(groups) or '<p class="muted">Nicio știre încă.</p>'))
    write("stiri.html", page("Știri", body))


def md_inline(s):
    s = E(s, quote=False)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", lambda m: '<a href="%s" rel="noopener" target="_blank">%s</a>' % (m.group(2).replace('"', "%22"), m.group(1)), s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return s


def md_to_html(text):
    out, lst = [], False
    for line in text.splitlines():
        t = line.strip()
        if re.match(r"^[-•*] ", t):
            if not lst:
                out.append('<ul class="plain">')
                lst = True
            out.append("<li>%s</li>" % md_inline(t[2:]))
            continue
        if lst:
            out.append("</ul>")
            lst = False
        if not t:
            continue
        h = re.match(r"^(#{1,4})\s+(.*)", t)
        if h:
            out.append("<h3>%s</h3>" % md_inline(h.group(2)))
        elif len(t) < 70 and not t.endswith(".") and "](" not in t:
            out.append("<h3>%s</h3>" % md_inline(t))  # titlurile scurte cu emoji din sumar
        else:
            out.append("<p>%s</p>" % md_inline(t))
    if lst:
        out.append("</ul>")
    return "\n".join(out)


def reports():
    out = []
    for f in sorted(glob.glob(os.path.join(DATA, "rapoarte", "*.md")), reverse=True):
        slug = os.path.basename(f)[:-3]
        with open(f, encoding="utf-8") as fh:
            text = fh.read()
        first = next((l.strip("# ").strip() for l in text.splitlines() if l.strip()), slug)
        out.append({"slug": slug, "titlu": first, "text": text})
    return out


def build_reports():
    rs = reports()
    items = "".join('<li><a href="/rapoarte/%s.html">%s</a></li>' % (r["slug"], E(r["titlu"])) for r in rs)
    write("rapoarte/index.html", page("Sumare lunare",
          '<h1>Sumare lunare</h1><p class="muted">Sumarele publicate de monitorizare (cu evaluarea RAV).</p>'
          + ('<ul class="news">%s</ul>' % items if items else '<p class="muted">Niciun sumar încă.</p>')))
    for r in rs:
        write("rapoarte/%s.html" % r["slug"], page(r["titlu"],
              '<p class="small"><a href="/rapoarte/">← Toate sumarele</a></p><div class="prose">%s</div>' % md_to_html(r["text"])))


def build_registru():
    titles = {"raport": "Raport documentar", "acte": "Acte normative", "evenimente": "Evenimente comune", "distributie": "Distribuție"}
    for f in glob.glob(os.path.join(CONT, "pagini", "*.html")):
        name = os.path.basename(f)[:-5]
        with open(f, encoding="utf-8") as fh:
            doc = fh.read()
        bar = BAR % (E(TITLU), "".join('<a style="color:#cfe0f3!important" href="/registru/%s.html">%s</a>' % (k, v) for k, v in titles.items()))
        doc = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + bar, doc, count=1)
        write("registru/%s.html" % name, doc)
    surse = load(os.path.join(CONT, "surse.json"), []) or []
    names = {c["id"]: c["nume"] for c in CATALOG}
    rows = "".join('<li><a href="%s" rel="noopener" target="_blank">%s</a> <span class="muted small">%s</span></li>'
                   % (E(s["url"]), E(s["url"]), ", ".join('<a href="/fise/%s.html">%s</a>' % (d, E(names[d])) if d in names else E(str(d)) for d in s["fise"]))
                   for s in surse)
    extra = ' · <a href="/registru/registru_original.xlsx">descarcă registrul Excel original</a>' if os.path.exists(os.path.join(CONT, "registru_original.xlsx")) else ""
    # sursele oficiale verificate automat de monitorizare (din config.json), ex. gestionare-sanctiuni.gov.md
    cfg = load(os.path.join(ROOT, "config.json"), {}) or {}
    oficiale = [x for x in cfg.get("sources", []) if x.get("type") in ("page", "sanctions_list") and x.get("enabled", True)]
    orows = "".join('<li><a href="%s" rel="noopener" target="_blank">%s</a></li>' % (E(x.get("record_url") or x["url"]), E(x.get("label") or x["url"])) for x in oficiale)
    write("registru/surse.html", page("Indexul surselor",
          '<h1>Indexul surselor</h1><h2>Surse oficiale verificate automat</h2><p class="muted">Monitorizarea le verifică de 4 ori pe zi și semnalează schimbările.</p>'
          '<ul class="plain">%s</ul><h2>Surse citate în fișe</h2><p class="muted">%d surse citate în fișe%s.</p><ul class="plain">%s</ul>' % (orows, len(surse), extra, rows)))


def build_conexiuni():
    import sys
    sys.path.insert(0, SITE)
    import conexiuni
    import conexiuni_pagini as cp
    persons = {p["id"]: p for p in load(os.path.join(ROOT, "persons.json"), []) or []}
    for pid, p in PERS.items():  # variantele de nume din data/persons completează persons.json
        persons.setdefault(pid, {"id": pid, "name": p.get("name"), "variants": p.get("variants", [])})
    date = conexiuni.build(CATALOG, persons, os.path.join(CONT, "fise"), PORTRETE)
    CX.update(date)
    ENT.update(json.load(open(os.path.join(SITE, "entitati.json"), encoding="utf-8")))
    write("conexiuni/date.json", json.dumps(date, ensure_ascii=False, separators=(",", ":")))
    os.makedirs(os.path.join(OUT, "js"), exist_ok=True)
    shutil.copy(os.path.join(SITE, "vendor", "cytoscape.min.js"), os.path.join(OUT, "js", "cytoscape.min.js"))
    shutil.copytree(os.path.join(CONT, "entitati"), os.path.join(OUT, "entitati"))
    proprii = os.path.join(SITE, "imagini_entitati")  # imaginile puse de utilizator au prioritate
    if os.path.isdir(proprii):
        for f in os.listdir(proprii):
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                shutil.copy(os.path.join(proprii, f), os.path.join(OUT, "entitati", f))
    write("conexiuni/index.html", page("Conexiuni", "<style>%s</style>%s<script>%s</script>"
                                       % (cp.SELECTIE_CSS, cp.SELECTIE_BODY, cp.SELECTIE_JS),
                                       "Generează schema conexiunilor dintre persoanele din registru"))
    write("conexiuni/graf.html", cp.GRAF_HTML.replace("%(titlu)s", E(TITLU)))
    return len(date["legaturi"])


def fila():
    """Titlul și iconița din fila browserului, puse la fel pe toate paginile (inclusiv fișe și schemă)."""
    import base64
    fav = os.path.join(SITE, "favicon.png")
    icon = ""
    if os.path.exists(fav):
        icon = '<link rel="icon" type="image/png" href="data:image/png;base64,%s">' % base64.b64encode(open(fav, "rb").read()).decode()
    for root, _, files in os.walk(OUT):
        for fn in files:
            if not fn.endswith(".html"):
                continue
            fp = os.path.join(root, fn)
            doc = open(fp, encoding="utf-8").read()
            head, sep, rest = doc.partition("</head>")
            if not sep:  # pagini fără <head> explicit (ex. raportul): până la primul <body> sau titlul existent
                m = re.search(r"<body\b|(?<=</title>)", doc)
                if not m:
                    continue
                head, sep, rest = doc[:m.start()], "", doc[m.start():]
            head = re.sub(r'<link rel="icon"[^>]*>', "", head)
            if TITLU_FILA:
                head, n = re.subn(r"<title>.*?</title>", "<title>%s</title>" % E(TITLU_FILA), head, count=1, flags=re.S)
                if not n:
                    head += "<title>%s</title>" % E(TITLU_FILA)
            open(fp, "w", encoding="utf-8").write(head + icon + sep + rest)


def build_excel():
    import sys
    sys.path.insert(0, SITE)
    import conexiuni
    import excel
    os.makedirs(os.path.join(OUT, "registru"), exist_ok=True)
    return excel.build(os.path.join(OUT, EXCEL.lstrip("/")), TITLU, ADRESA, CATALOG, PERS, MENT, count30, CX,
                       lambda pid: conexiuni.fisa_text(os.path.join(CONT, "fise", pid + ".html")), DISCLAIMER)


def main():
    if not CATALOG:
        raise SystemExit("Lipsește site/continut/meta.json: rulați întâi site/extrage_registru.py")
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    write("stil.css", CSS)
    # Cloudflare: nimic nu se indexează, nimic nu se păstrează în cache-uri publice
    write("_headers", "/*\n  X-Robots-Tag: noindex, nofollow\n  Cache-Control: private, no-cache\n  Referrer-Policy: no-referrer\n")
    write("robots.txt", "User-agent: *\nDisallow: /\n")
    shutil.copy(os.path.join(CONT, "cautare.json"), os.path.join(OUT, "cautare.json"))
    if PORTRETE:
        shutil.copytree(os.path.join(CONT, "portrete"), os.path.join(OUT, "portrete"))
    xlsx = os.path.join(CONT, "registru_original.xlsx")
    if os.path.exists(xlsx):
        os.makedirs(os.path.join(OUT, "registru"), exist_ok=True)
        shutil.copy(xlsx, os.path.join(OUT, "registru", "registru_original.xlsx"))
    build_index()
    nl = build_conexiuni()
    for i, c in enumerate(sorted(CATALOG, key=lambda c: c["n"]), 1):
        build_person(i, c)
        build_fisa(c)
    build_news()
    build_reports()
    build_registru()
    build_excel()
    fila()
    print("Conexiuni: %d legături găsite în fișe." % nl)
    n = sum(len(fs) for _, _, fs in os.walk(OUT))
    print("Site construit în public/: %d fișiere, portrete %s." % (n, "afișate" if PORTRETE else "ascunse"))


if __name__ == "__main__":
    main()
