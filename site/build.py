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
import sys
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
    if "data-nav" in text:  # marchează în meniu secțiunea paginii curente
        cur = "/" + rel.replace(os.sep, "/")
        cur = cur[:-10] if cur.endswith("/index.html") else cur
        hrefs = re.findall(r'<a href="([^"]+)" data-nav>', text)
        if cur.startswith("/persoane/A") or cur.startswith("/fise/A"):
            best = "/conexe/"  # persoanele conexe au ID-uri A01, A02…
        elif cur.startswith("/persoane/O") or cur.startswith("/fise/O"):
            best = "/organizatii/"  # organizațiile monitorizate au ID-uri O01, O02…
        elif cur.startswith("/persoane/"):
            best = "/"
        else:
            best = max((h for h in hrefs if cur.startswith(h)), key=len, default="")
        text = re.sub(r'<a href="([^"]+)" data-nav>', lambda m: '<a href="%s"%s>' % (m.group(1), ' class="on"' if m.group(1) == best else ""), text)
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
TITLU = SET.get("titlu", "Registrul sancțiunilor RM")
ADRESA = SET.get("adresa", "https://monitor-sanctiuni.pages.dev").rstrip("/")
TITLU_FILA = SET.get("titlu_fila", "")  # textul din fila browserului, același pe toate paginile
EXCEL = "/registru/OSINT-MD_Registru.xlsx"  # regenerat la fiecare construire a site-ului

CATALOG = load(os.path.join(CONT, "meta.json"), [])
# Persoane conexe: NU sunt sancționate, dar sunt vizate indirect alături de persoanele sancționate
# (ex. coinculpați, beneficiari sau decidenți în dosarele acestora). ID-uri A01, A02… ca în monitorizare.
CONEXE = load(os.path.join(CONT, "conexe.json"), []) or []
# Organizații monitorizate (04.12.2026): partide, instituții, asociații urmărite pentru legăturile cu persoanele din registru.
# Aceeași structură ca persoanele conexe (fișă, profil, biografie = istoric cronologic, legături), ID-uri O01, O02…,
# plus: „organizatie”: true, „statut”, „insigne”, „regimuri” (sancțiunile organizației înseși), „date_identificare”,
# „entitate” (id din site/entitati.json pe care îl înlocuiește în schema conexiunilor), „logo”: true (sigla în loc de portret).
ORGS = load(os.path.join(CONT, "organizatii.json"), []) or []
# Biografia cronologică a persoanelor sancționate (cele conexe o au în conexe.json): {id: [{data, text, acuzare, condamnare?, surse}]}
BIO = load(os.path.join(CONT, "biografii.json"), {}) or {}
for _c in CATALOG:
    if BIO.get(_c["id"]):
        _c["biografie"] = BIO[_c["id"]]
_LUNI_DU = re.compile(r"\b(?:du|din) (\d{2})[/.](\d{2})[/.](\d{4})")


_LUNI_RO = {"ianuarie": 1, "februarie": 2, "martie": 3, "aprilie": 4, "mai": 5, "iunie": 6, "iulie": 7, "august": 8,
            "septembrie": 9, "octombrie": 10, "noiembrie": 11, "decembrie": 12, "începutul": 1, "inceputul": 1,
            "primăvara": 4, "primavara": 4, "vara": 7, "toamna": 10, "sfârșitul": 12, "sfarsitul": 12}


def _cheie_data(d):
    """Cheie de ordonare pentru „20.04.2022”, „04.2022”, „2022”, „2014–2016”; fără dată = la final."""
    d = (d or "").strip().lower()
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", d)
    if m:
        return (int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.search(r"(\d{1,2})\.(\d{4})", d)
    if m:
        return (int(m.group(2)), int(m.group(1)), 0)
    m = re.search(r"([a-zăâîșțş]+)\s+(?:lui\s+)?(1[89]\d\d|20\d\d)", d)
    if m and m.group(1) in _LUNI_RO:  # „mai 2023”, „vara 2023”, „decembrie 2025 – ianuarie 2026”
        return (int(m.group(2)), _LUNI_RO[m.group(1)], 0)
    m = re.search(r"(1[89]\d\d|20\d\d)", d)
    if m:
        return (int(m.group(1)), 0, 0)
    return (9999, 99, 99)


def _regim_bio(text):
    """„Sancționat de Uniunea Europeană (UKR); …” → „Uniunea Europeană” (cine a sancționat), altfel ""."""
    m = re.match(r"(?:Sancționat\S*|Desemnare pe lista de sancțiuni:)\s*(?:de\s+)?([^(;.]+)", text or "")
    return m.group(1).strip() if m else ""


def bio_normalizata(bio):
    """Biografia așa cum apare pe site și în fișă (15.12.2026):
    - desemnările nedatate care au data actului în text („(UE) 2023/1765 du 13/09/2023”) primesc acea dată;
    - o desemnare nedatată a unei autorități care are deja o desemnare datată nu se mai repetă;
    - ordine cronologică, cele fără dată la final, cu eticheta „dată neindicată în listă”."""
    if not bio:
        return bio
    out = []
    for b in bio:
        b = dict(b)
        d = (b.get("data") or "").strip()
        if not d or d.lower().startswith("nedatat"):
            m = _LUNI_DU.search(b.get("text", ""))
            b["data"] = "%s.%s.%s" % m.groups() if m else ""
        out.append(b)
    datate = {_regim_bio(b["text"]) for b in out if b.get("data") and _regim_bio(b.get("text"))}
    out = [b for b in out if b.get("data") or not _regim_bio(b.get("text")) or _regim_bio(b["text"]) not in datate]
    for b in out:
        if not b.get("data"):
            b["data"] = "dată neindicată în listă"
    return sorted(out, key=lambda b: _cheie_data(b.get("data")))


for _c in CATALOG + CONEXE + ORGS:
    if _c.get("biografie"):
        _c["biografie"] = bio_normalizata(_c["biografie"])
# Conturile publice proprii (Telegram și rețele sociale): {id: {nota, conturi: [{platforma, nume, url, rol, verificare, stare, ...}]}}
CONTURI = load(os.path.join(CONT, "conturi.json"), {}) or {}
for _c in CATALOG + CONEXE + ORGS:
    if CONTURI.get(_c["id"]):
        _c["conturi"] = CONTURI[_c["id"]]
PERS = {}
CX = {}   # conexiunile (completate de build_conexiuni)
ENT = {}  # site/entitati.json
for f in glob.glob(os.path.join(DATA, "persons", "*.json")):
    p = load(f, {})
    if p.get("id"):
        PERS[p["id"]] = p


try:  # aceleași reguli de relevanță ca în canalul Telegram (monitor.py)
    sys.path.insert(0, ROOT)
    import monitor as _mon
except Exception:  # noqa: BLE001
    _mon = None


def regimuri_oficiale():
    """Persoană (id) → regimurile în care o găsește monitorul în listele oficiale citite (UE, SUA, Regatul Unit, Canada).
    Completează insignele din fișă: fișele nu menționau, de ex., listele Canadei sau Regatului Unit pentru Șor."""
    out = {}
    st = load(os.path.join(ROOT, "state", "state.json"), {}) or {}
    if not _mon:
        return out
    try:
        pers = load(os.path.join(ROOT, "persons.json"), []) or []
        mt, ids = _mon.Matcher(pers), {p["n"]: p["id"] for p in pers}
        for key, lab in (("list:eu", "UE"), ("list:ofac", "SUA"), ("list:uk", "Regatul Unit"), ("list:canada", "Canada")):
            for e in (st.get(key) or {}).values():
                for n in {n for nm in e.get("names", []) for n in mt.in_name(nm)}:
                    out.setdefault(ids.get(n), set()).add(lab)
    except Exception:  # noqa: BLE001
        return {}
    return out


REGIMURI_OFICIALE = regimuri_oficiale()


def de_ce(x):
    """Categoriile „De ce contează” ale unei mențiuni (salvate de monitor sau recalculate din titlu).
    Doar la postările Telegram (03.12): pe articolele de presă eticheta automată era des greșită."""
    if not (x.get("neverificat") or x.get("tip") == "telegram"):
        return []
    if x.get("interes_national"):
        return x["interes_national"]
    return _mon.national_threats(x.get("titlu", "")) if _mon else []


def relevanta(x):
    """Postările Telegram apar pe site doar dacă sunt despre sancțiuni/dosare sau într-o categorie „De ce contează”
    (ca în canalul Telegram); restul rămân în data/mentiuni, dar nu se afișează. Presa apare toată."""
    if not (x.get("neverificat") or x.get("tip") == "telegram") or not _mon:
        return True
    return bool(de_ce(x)) or _mon.sanctions_related(x.get("titlu", ""))


def _matcher():
    try:
        pers = load(os.path.join(ROOT, "persons.json"), []) or []
        return _mon.Matcher(pers), {p["id"]: p for p in pers}
    except Exception:  # noqa: BLE001
        return None, {}


_MT, _PJ = _matcher() if _mon else (None, {})


def exclusa(pid, x):
    """Mențiune găsită doar printr-o expresie exclusă de utilizatoare (persons.json „excluse_text”, ex. altă persoană cu același
    nume de familie): nu se afișează, chiar dacă a fost salvată în dosar înainte de excludere."""
    p = _PJ.get(pid) or {}
    if not _MT or not p.get("excluse_text"):
        return False
    t = norm(x.get("titlu", ""))
    if not any(norm(e) in t for e in p["excluse_text"]):
        return False
    return p["n"] not in _MT.in_text(x.get("titlu", ""))


def _nu_despre():
    """link -> numele persoanelor despre care știrea NU este (corectarea „Nu e despre…” din pagina Trend știri)."""
    m = load(os.path.join(CONT, "ton_manual.json"), {}) or {}
    return {k: set(v["nu_despre"]) for k, v in m.items() if isinstance(v, dict) and v.get("nu_despre")}


NU_DESPRE = _nu_despre()


def _manual_issue():
    """link -> numărul trimiterii (issue) care a pus corectarea pe site (0 = corectare mai veche, fără număr).
    Pagina „Trend știri” șterge din bara „⏳ trimise” corectările care au ajuns, inclusiv cele scoase din dosar."""
    m = load(os.path.join(CONT, "ton_manual.json"), {}) or {}
    return {k: (v.get("issue") or 0) if isinstance(v, dict) else 0 for k, v in m.items() if not k.startswith("_")}
NUME_ID = {c["id"]: c["nume"] for c in CATALOG + CONEXE + ORGS}


def mentions(pid):
    """Mențiunile unei persoane, fără repetări (același link sau același titlu în aceeași zi)."""
    seen, out = set(), []
    for x in sorted(load(os.path.join(DATA, "mentiuni", pid + ".json"), []) or [],
                    key=lambda x: x.get("data", ""), reverse=True):
        if not relevanta(x) or exclusa(pid, x) or NUME_ID.get(pid) in NU_DESPRE.get(x.get("link"), ()):
            continue
        k1 = x.get("link")
        k2 = (x.get("data", "")[:10], norm(x.get("titlu"))[:80])
        if k1 in seen or k2 in seen:
            continue
        seen.update([k1, k2])
        out.append(x)
    return out


MENT = {c["id"]: mentions(c["id"]) for c in CATALOG + CONEXE + ORGS}
sys.path.insert(0, SITE)
import despre  # noqa: E402
import sunet  # noqa: E402
import ghid  # noqa: E402  ghidul „Cum folosești registrul”
import ton  # noqa: E402  tonul știrilor și trendul
ton.incarca_manual(CONT)


def subiecte(ms):
    """Pentru fila Presă: același subiect (aceeași zi sau ±2 zile, alte publicații, română și rusă) o singură dată.
    Folosește aceleași reguli ca postările din Telegram (monitor.py). Varianta în română rămâne titlul principal,
    celelalte articole apar la „Scriu și”."""
    try:
        sys.path.insert(0, ROOT)
        import monitor as mon
        if not mon.PERSON_TOKENS:
            mon.set_name_tokens(load(os.path.join(ROOT, "persons.json"), []) or [])
    except Exception:  # noqa: BLE001 — fără monitor.py, lista rămâne neconsolidată
        return [dict(x, _alte=[]) for x in ms]
    grupe = []
    for x in sorted(ms, key=lambda x: (x.get("data", ""), mon.is_cyrillic(x.get("titlu", ""))), reverse=False):
        ev = mon.event_tokens(x.get("titlu", ""))
        tk = mon.title_tokens(x.get("titlu", ""))
        gasit = None
        for g in grupe:
            try:
                zile = abs((dt.date.fromisoformat(g["data"][:10]) - dt.date.fromisoformat(x.get("data", "")[:10])).days)
            except ValueError:
                continue
            if zile <= 2 and (mon.similar(tk, g["_t"]) >= 0.55 or mon.same_event(
                    ev, g["_e"], x.get("persoane", []), g.get("persoane", []), zile * 24)):
                gasit = g
                break
        if gasit:
            gasit["_alte"].append(x)
        else:
            grupe.append(dict(x, _alte=[], _t=tk, _e=ev))
    out = []
    for g in grupe:
        # titlul principal: întâi presa (nu Telegram, care e neverificat), apoi varianta în română
        toate = [{k: v for k, v in g.items() if not k.startswith("_")}] + g["_alte"]
        cheie = lambda y: (bool(y.get("neverificat") or y.get("tip") == "telegram"), mon.is_cyrillic(y.get("titlu", "")))
        princ = min(toate, key=cheie)
        out.append(dict(princ, _alte=[y for y in toate if y is not princ]))
    return sorted(out, key=lambda x: x.get("data", ""), reverse=True)
_SUB = {}


def subiecte_p(pid):
    if pid not in _SUB:
        _SUB[pid] = subiecte(MENT[pid])
    return _SUB[pid]


def evenimente_presa(pid):
    """Subiectele de presă ale persoanei (aceleași ca la Ultimele știri și la Presă: presa toată, Telegram doar dacă e relevant,
    același subiect o singură dată) ca evenimente datate: alimentează „Cele mai recente evenimente”, Cronologia și fișa."""
    out = []
    for x in subiecte_p(pid):
        d = (x.get("data") or "")[:10]
        if not re.match(r"\d{4}-\d\d-\d\d$", d) or not x.get("titlu"):
            continue
        link = x.get("link", "")
        out.append({"d": d, "t": x["titlu"], "link": link, "pub": x.get("publicatie") or domain(link),
                    "tg": bool(x.get("neverificat") or x.get("tip") == "telegram"),
                    "rus": bool(stat_rus(x.get("publicatie", ""), link)), "niv": nivel(x.get("publicatie", ""), link), "ton": ton.ton(x)[0],
                    "alte": [{"pub": y.get("publicatie") or domain(y.get("link", "")), "link": y.get("link", ""),
                              "rus": bool(stat_rus(y.get("publicatie", ""), y.get("link", ""))),
                              "niv": nivel(y.get("publicatie", ""), y.get("link", ""))} for y in (x.get("_alte") or [])[:6]]})
    return out


AZI = now_chisinau()
LIMITA30 = (AZI.date() - dt.timedelta(days=30)).isoformat()


def count30(pid):
    return sum(1 for x in MENT[pid] if x.get("data", "") >= LIMITA30)


# ---------------------------------------------------------------- aspect

CSS = """
:root{--bg:#f4f6fb;--card:#fff;--ink:#0f172a;--ink2:#334155;--muted:#526075;--line:#e2e8f0;--line2:#eef2f7;
--brand:#4f46e5;--brand2:#7c3aed;--accent:#4f46e5;--cyan:#06b6d4;--chip:#eef2f7;--warn:#fffbeb;--warnline:#f3d98b;
--r:16px;--shadow:0 1px 2px rgba(15,23,42,.05),0 10px 30px -14px rgba(15,23,42,.18);
--font:Inter,"Segoe UI",system-ui,-apple-system,Arial,sans-serif}
*{box-sizing:border-box}html{background:var(--bg)}
body{margin:0;color:var(--ink);font:14.5px/1.55 var(--font);-webkit-font-smoothing:antialiased;
background:radial-gradient(1200px 500px at 100% -10%,#dff6fb 0%,rgba(223,246,251,0) 60%),radial-gradient(900px 500px at 30% -20%,#ecebff 0%,rgba(236,235,255,0) 60%),var(--bg);background-attachment:fixed}
body.app{display:flex;min-height:100vh}
a{color:var(--brand);text-decoration:none;font-weight:500}a:hover{text-decoration:underline}
/* ---------- bara laterală ---------- */
aside.side{width:248px;flex:none;background:linear-gradient(180deg,#0b1020 0%,#171847 100%);color:#c7d2fe;padding:24px 16px 18px;
display:flex;flex-direction:column;gap:2px;position:sticky;top:0;height:100vh;overflow:auto}
.brand{display:flex;align-items:center;gap:12px;margin:0 4px 24px;color:#fff}.brand:hover{text-decoration:none}
.brand .logo{width:56px;height:56px;flex:none;border-radius:16px;object-fit:cover;border:2px solid rgba(165,180,252,.55);
box-shadow:0 0 18px rgba(34,211,238,.35);transition:transform .25s ease}.brand:hover .logo{transform:translateY(-2px) rotate(-3deg)}
.brand b{display:block;color:#fff;font-size:20px;font-weight:800;letter-spacing:.04em;line-height:1.15}
.brand small{display:block;color:#94a3b8;font-size:12.5px;line-height:1.35;margin-top:3px}
.nav-label{font-size:11px;text-transform:uppercase;letter-spacing:.14em;color:#a5b4cf;margin:16px 12px 6px;font-weight:600}
nav.menu{display:flex;flex-direction:column;gap:2px}
nav.menu a{display:flex;align-items:center;gap:10px;color:#cbd5e1;padding:9px 12px;border-radius:12px;font-weight:500;font-size:14.5px;transition:background .15s,color .15s}
nav.menu a i{width:8px;height:8px;border-radius:50%;background:#475569;flex:none;transition:background .15s,box-shadow .15s}
nav.menu a:hover{background:rgba(255,255,255,.06);color:#fff;text-decoration:none}
nav.menu a.on{background:rgba(99,102,241,.24);color:#fff;box-shadow:inset 0 0 0 1px rgba(165,180,252,.18)}
nav.menu a.on i{background:#a5b4fc;box-shadow:0 0 0 4px rgba(165,180,252,.18)}
nav.menu a.xl{margin:14px 4px 0;justify-content:center;color:#fff;font-weight:600;background:linear-gradient(135deg,#e11d48,#be123c);
box-shadow:0 8px 18px -8px rgba(225,29,72,.75)}nav.menu a.xl i{display:none}nav.menu a.xl:hover{filter:brightness(1.07)}
.side-foot{margin-top:auto;padding:18px 8px 0;font-size:12px;color:#a5b4cf;line-height:1.5}
.side-foot .priv{display:inline-block;background:rgba(244,63,94,.16);color:#fda4af;border-radius:999px;padding:2px 10px;font-weight:600;margin-bottom:6px}
/* ---------- conținut ---------- */
main.content{flex:1;min-width:0;padding:28px 32px 0}
.wrap{max-width:1240px;margin:0 auto}
h1{font-size:26px;line-height:1.25;margin:0 0 4px;font-weight:700;letter-spacing:-.02em}
h2{font-size:17px;margin:30px 0 12px;font-weight:700;letter-spacing:-.01em}
h3{font-weight:600}
.muted{color:var(--muted)}.small{font-size:13px}
.note{background:var(--warn);border:1px solid var(--warnline);border-left:4px solid #f59e0b;border-radius:12px;padding:11px 15px;font-size:14px;margin:16px 0;color:#713f12}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:18px 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:15px 18px;position:relative;overflow:hidden;box-shadow:var(--shadow);
font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600}
.stat::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:linear-gradient(180deg,var(--brand),var(--cyan))}
.stat b{display:block;font-size:26px;font-weight:700;letter-spacing:-.02em;color:var(--ink);text-transform:none;font-variant-numeric:tabular-nums;margin-bottom:2px}
.tools{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin:16px 0}
input[type=search],input[type=text],select{font:inherit;font-size:15px;padding:12px 15px;border-radius:12px;border:1px solid var(--line);background:#fff;color:var(--ink);outline:none;transition:border-color .15s,box-shadow .15s}
input[type=search]:focus,input[type=text]:focus,select:focus{border-color:#a5b4fc;box-shadow:0 0 0 4px rgba(79,70,229,.12)}
input[type=search]{flex:1;min-width:220px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:16px;display:flex;gap:13px;color:inherit;box-shadow:var(--shadow);font-weight:400;
transition:transform .12s,box-shadow .15s,border-color .15s}
.card:hover{text-decoration:none;border-color:#c7d2fe;transform:translateY(-2px);box-shadow:0 1px 2px rgba(15,23,42,.05),0 18px 34px -16px rgba(79,70,229,.35)}
.av{width:56px;height:56px;border-radius:14px;flex:none;object-fit:cover;object-position:50% 25%;background:var(--chip);display:flex;align-items:center;justify-content:center;font-weight:700;color:var(--muted);box-shadow:0 0 0 1px var(--line)}
.av.big{width:132px;height:132px;font-size:30px;border-radius:18px}
.card h3{margin:0;font-size:15.5px;letter-spacing:-.01em}.card p{margin:4px 0 0;font-size:13px;color:var(--muted)}
.chip{display:inline-block;background:#eef2ff;color:#3730a3;border-radius:999px;padding:3px 10px;font-size:12px;font-weight:600;margin:6px 4px 0 0}
.chip.hot{background:#fee2e2;color:#991b1b}
.head{display:flex;gap:22px;align-items:flex-start;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:22px;box-shadow:var(--shadow);position:relative;overflow:hidden}
.head::before{content:"";position:absolute;left:0;right:0;top:0;height:4px;background:linear-gradient(90deg,var(--brand),var(--brand2),var(--cyan))}
.head .info{flex:1;min-width:240px}
dl.facts{display:grid;grid-template-columns:max-content 1fr;gap:0;margin:14px 0 0;font-size:14px;border-top:1px solid var(--line2)}
dl.facts dt,dl.facts dd{padding:8px 0;border-bottom:1px solid var(--line2)}
dl.facts dt{color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.05em;font-weight:600;padding-right:22px;padding-top:10px}dl.facts dd{margin:0}
.btn{display:inline-block;background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff;border-radius:12px;padding:10px 17px;font-weight:600;margin:14px 8px 0 0;
box-shadow:0 8px 18px -8px rgba(79,70,229,.7);transition:transform .08s,filter .15s}
.btn.alt{background:#eef2ff;color:var(--brand);box-shadow:none}.btn:hover{text-decoration:none;filter:brightness(1.06)}.btn:active{transform:translateY(1px)}
ul.news{list-style:none;padding:0;margin:0;background:var(--card);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow);overflow:hidden}
ul.news li{padding:12px 18px;border-top:1px solid var(--line2);transition:background .12s}ul.news li:first-child{border-top:0}
ul.news li:hover{background:#f5f7ff}ul.news li>a{color:var(--ink);font-weight:600}
ul.news .meta{font-size:12.5px;color:var(--muted);margin-top:2px}
ul.news .meta .dece{color:#9a3412;font-style:italic}
.prose{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:8px 24px;box-shadow:var(--shadow)}
.prose p{margin:12px 0}.prose h3{margin:20px 0 6px;font-size:16px}
ul.plain{padding:14px 18px 14px 38px;background:var(--card);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow)}ul.plain li{margin:5px 0;word-break:break-word}
footer{color:var(--muted);font-size:12.5px;padding:22px 0 30px;margin-top:34px;border-top:1px solid var(--line)}
.hidden{display:none!important}
@media (max-width:900px){body.app{flex-direction:column}
aside.side{width:auto;height:auto;position:static;padding:14px 14px 10px;gap:0}
.brand{margin:0 0 10px}.brand .logo{width:42px;height:42px;border-radius:12px}.brand b{font-size:17px}
.nav-label{display:none}.side-foot{padding:6px 0 0}.side-foot .foot-txt{display:none}
nav.menu{flex-direction:row;flex-wrap:wrap;gap:4px}nav.menu a{padding:6px 10px;font-size:13.5px}nav.menu a i{display:none}
nav.menu a.xl{margin:0}
main.content{padding:20px 16px 0}}
@media (max-width:560px){aside.side{display:flex;flex-direction:row;flex-wrap:wrap;justify-content:space-between;align-items:center;padding:10px 12px 8px}
.brand{flex:1;margin:0 0 6px}.brand .logo{width:36px;height:36px;border-radius:10px}.brand b{font-size:16px}.brand small{display:none}
nav.menu{width:100%;order:3}nav.menu:last-of-type{width:auto;order:1;margin:0 0 6px}nav.menu a.xl{padding:6px 10px;font-size:13px}
h1{font-size:22px}.av.big{width:92px;height:92px}.stats{grid-template-columns:repeat(2,1fr);gap:8px}.stat{padding:10px 12px;font-size:10px;letter-spacing:.03em}.stat b{font-size:21px}}
/* ---------- layout lat, compact (18.12.2026) ---------- */
.wrap{max-width:1680px}
main.content{padding:20px 28px 0}
aside.side{padding:18px 14px 14px}.brand{margin:0 4px 14px}.nav-label{margin:10px 12px 4px}
nav.menu a{padding:7px 12px}nav.menu a.xl{margin:10px 4px 0}
h1{font-size:24px;margin:0 0 2px}h2{margin:24px 0 10px}
.stats{grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:12px 0}
.stat{padding:11px 16px}.stat b{font-size:24px;margin-bottom:0}
.tools{display:grid;grid-template-columns:minmax(220px,2.2fr) repeat(3,minmax(150px,1fr));gap:12px;margin:12px 0}
.tools input[type=search],.tools select{width:100%;min-width:0;padding:11px 14px}
.grid{grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:14px}
.card{flex-direction:column;gap:10px}
.card .cb{display:flex;gap:13px;flex:1;min-width:0}.card .cb>div{min-width:0}
.card .cb p.rz{display:-webkit-box;-webkit-line-clamp:6;-webkit-box-orient:vertical;overflow:hidden}
.card .cf{display:flex;flex-wrap:wrap;align-items:center;gap:6px;border-top:1px solid var(--line2);padding-top:9px;font-size:12px;color:var(--muted)}
.card .cf .jb{background:#eef2ff;color:#3730a3;border-radius:6px;padding:1px 7px;font-weight:700;font-size:11px;letter-spacing:.03em}
.card .cf .cx{color:var(--brand);font-weight:600;cursor:pointer;border-radius:6px;padding:1px 4px}.card .cf .cx:hover,.card .cf .cx:focus-visible{background:#eef2ff;text-decoration:underline}
.card .cf .fr{margin-left:auto;display:flex;gap:12px;align-items:baseline;flex-wrap:wrap;justify-content:flex-end}.card .cf .lm{white-space:nowrap}.card .cf .vf{color:var(--brand);font-weight:600;white-space:nowrap}
/* 18.12.2026 (cerut): fișele din liste ies în evidență cu umbră bleumarin rgb(0,45,97); portretele mari, cu contur, ca în fișa OSINT (140 px) */
.card{box-shadow:0 2px 4px rgba(0,45,97,.10),0 10px 24px -8px rgba(0,45,97,.45)}
.card:hover{box-shadow:0 2px 6px rgba(0,45,97,.16),0 18px 36px -10px rgba(0,45,97,.60)}
.card .av{width:140px;height:140px;border-radius:12px;border:3px solid rgb(0,45,97);box-shadow:none;box-sizing:border-box;font-size:30px}
@media (max-width:640px){.card .av{width:96px;height:96px;font-size:22px}}
@media (max-width:900px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.tools{grid-template-columns:1fr 1fr}.tools input[type=search]{grid-column:1/-1}main.content{padding:16px 14px 0}}
@media (max-width:560px){.tools{grid-template-columns:1fr}.grid{grid-template-columns:1fr}}
""" + ghid.CSS

# tema aplicată și documentelor importate (fișe, raport, acte, evenimente), peste stilul lor propriu
DOC_CSS = """
body{font-family:Inter,"Segoe UI",system-ui,sans-serif!important;background:#f4f6fb!important;color:#0f172a!important;-webkit-font-smoothing:antialiased}
a{color:#4f46e5!important;overflow-wrap:anywhere}
.top,main>header:not(.hero){background:linear-gradient(120deg,#0b1020 0%,#171847 70%,#312e81 100%)!important;color:#fff!important;border:0!important}
.hero-title{background:linear-gradient(110deg,#4f46e5,#7c3aed)!important;color:#fff!important}
.hero,.panel,.card,section{border:1px solid #e2e8f0!important;border-radius:16px!important;box-shadow:0 1px 2px rgba(15,23,42,.05),0 10px 30px -14px rgba(15,23,42,.18)!important}
nav a,.chip{background:#eef2ff!important;border:1px solid #e0e7ff!important;border-radius:999px!important;color:#3730a3!important;text-decoration:none!important;font-weight:600}
.notice{background:#eef2ff!important;border-left:4px solid #4f46e5!important;border-radius:12px!important}
input{border-radius:12px!important;border:1px solid #e2e8f0!important}
th{background:#f8fafc!important;color:#64748b!important;text-transform:uppercase;font-size:11.5px;letter-spacing:.06em}
.kpi{position:relative;overflow:hidden}.kpi::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:linear-gradient(180deg,#4f46e5,#06b6d4)}
.hero h1,.hero h2,.hero h3,.profile h1,.profile h3{color:#0f172a!important;font-weight:800!important;letter-spacing:-.01em}
.hero small,.facts small,.muted,span.muted,p.muted{color:#475569!important}
.network .pair>div,.network .center{background:linear-gradient(135deg,#312e81,#4338ca)!important;color:#fff!important}
.network .center{background:linear-gradient(135deg,#4f46e5,#7c3aed)!important}
small,.stage small{color:#475569!important}
.network .pair small,.network .center small{color:#e0e7ff!important}.network .pair a,.network .center a{color:#fff!important;text-decoration:underline}
.top small,main>header:not(.hero) small,.hero-title small{color:#cbd5e1!important}
#topbar-osint a{color:#fff!important;text-decoration:none!important}#topbar-osint a:hover{text-decoration:underline!important}
"""

NAV = [("/", "Persoane"), ("/conexe/", "Persoane conexe"), ("/organizatii/", "Organizații"), ("/conexiuni/", "Conexiuni"), ("/stiri.html", "Știri"), ("/trend/", "Trend știri"),
       ("/rapoarte/", "Sumare lunare"),
       ("/registru/raport.html", "Raport"), ("/registru/acte.html", "Acte normative"),
       ("/registru/evenimente.html", "Evenimente"), ("/registru/surse.html", "Surse"), (EXCEL, "⬇ Excel")]

DISCLAIMER = ("Persoanele fără condamnare definitivă sunt prezumate nevinovate; acolo unde nu există "
              "o hotărâre definitivă, faptele sunt prezentate ca acuzații. Apariția unui nume într-o "
              "publicație nu confirmă conținutul acesteia.")


GRUPURI = [("Registru", NAV[:7]), ("Documente", NAV[7:11])]
_m = re.match(r"\[(.+?)\]\s*(.+)", TITLU)
BRAND = (_m.group(1), _m.group(2)) if _m else (TITLU, "")


def _logo():
    # un singur fișier /favicon.png (copiat în fila()), păstrat de browser în cache, nu inclus în fiecare pagină
    if not os.path.exists(os.path.join(SITE, "favicon.png")):
        return ""
    return '<img class="logo" alt="" src="/favicon.png">'


LOGO = _logo()


def page(title, body, desc=""):
    side = despre.BUTON + ghid.BUTON + "".join('<div class="nav-label">%s</div><nav class="menu">%s</nav>'
                   % (E(g), "".join('<a href="%s" data-nav><i></i>%s</a>' % (h, E(t)) for h, t in items))
                   for g, items in GRUPURI)
    side += '<nav class="menu"><a class="xl" href="%s" download>⬇ Descarcă Excel</a></nav>' % EXCEL
    return ("<!doctype html><html lang=\"ro\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"robots\" content=\"noindex,nofollow\">"
            "<title>%s · %s</title><meta name=\"description\" content=\"%s\">"
            "<link rel=\"stylesheet\" href=\"/fonturi.css\"><link rel=\"stylesheet\" href=\"/stil.css\"></head><body class=\"app\">"
            "<aside class=\"side\"><a class=\"brand\" href=\"/\">%s<span><b>%s</b><small>%s</small></span></a>%s"
            "<div class=\"side-foot\"><span class=\"priv\">privat</span>" + sunet.BUTON + "<br><span class=\"foot-txt\">Actualizat: %s<br>(ora Chișinăului)</span></div></aside>"
            "<main class=\"content\"><div class=\"wrap\">%s"
            "<footer>%s<br>Pagină privată, nu o distribui.</footer></div></main>" + ghid.modal_html() + "<script>" + ghid.HL_JS + "</script><script>" + ghid.JS + "</script><script>" + sunet.JS + "</script></body></html>"
            ) % (E(title), E(TITLU), E(desc), LOGO, E(BRAND[0]), E(BRAND[1]), side,
                 AZI.strftime("%d.%m.%Y %H:%M"), body, E(DISCLAIMER))


def avatar(c, big=False):
    cls = "av big" if big else "av"
    if PORTRETE and c.get("portret"):
        poz = (SET.get("incadrare") or {}).get(c["id"])
        style = ' style="object-position:%s"' % E(poz) if poz else ""
        if c.get("logo"):  # organizații: sigla se vede întreagă, pe fundal alb
            style = ' style="object-fit:contain;background:#fff"'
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
    alte = x.get("_alte") or []
    if alte:
        extra += " · scriu și " + ", ".join('<a href="%s" rel="noopener" target="_blank">%s</a>'
                                           % (E(y.get("link", "")), E(y.get("publicatie") or domain(y.get("link", ""))))
                                           + stat_rus(y.get("publicatie", ""), y.get("link", "")) + niv_html(y.get("publicatie", ""), y.get("link", ""))
                                           for y in alte[:6])
    if x.get("neverificat") or x.get("tip") == "telegram":  # postare Telegram: neverificată editorial
        extra = ' · <i title="Postare Telegram, neverificată editorial">neverificat</i>' + extra
    motive = de_ce(x)
    if motive:
        extra += ' · <span class="dece" title="De ce contează">🛡 %s</span>' % E(", ".join(motive[:3]))
    t, cuv = ton.ton(x)
    dot = '<span class="tr-dot %s" title="Ton: %s%s"></span>' % (t, ton.ETICHETA[t], (" (" + ", ".join(dict.fromkeys(cuv))[:80] + ")") if cuv else "")
    return ('<li>%s<a href="%s" rel="noopener" target="_blank">%s</a><div class="meta">%s · %s%s%s</div></li>'
            % (dot, E(x.get("link", "")), E(x.get("titlu", "")), fmt_date(x.get("data", "")),
               E(x.get("publicatie", "")) + stat_rus(x.get("publicatie", ""), x.get("link", "")) + niv_html(x.get("publicatie", ""), x.get("link", "")), extra, who))


def nivel(publicatie, link):
    """Nivelul sursei A1–A5 (site/continut/niveluri_surse.json, aceeași regulă ca în canalul Telegram)."""
    return _mon.source_level(publicatie, link) if _mon else ""


def niv_html(publicatie, link=""):
    """Insigna nivelului sursei, ex. <span class="niv nA2">A2</span>; primește și direct nivelul („A2”)."""
    lvl = publicatie if re.match(r"A[1-5]$", publicatie or "") and not link else nivel(publicatie, link)
    if not lvl:
        return ""
    nv = (_mon._niv_cfg()["cfg"].get("niveluri") or {}).get(lvl, {}) if _mon else {}
    return ' <span class="niv n%s" title="%s">%s</span>' % (lvl, E("%s · %s: %s" % (lvl, nv.get("nume", ""), nv.get("descriere", ""))), lvl)


def niv_legenda(titlu="Ce înseamnă nivelurile surselor", deschis=True):
    """Legenda A1–A5: insigna, numele și ce înseamnă fiecare nivel (din niveluri_surse.json)."""
    nivs = (_mon._niv_cfg()["cfg"].get("niveluri") or {}) if _mon else {}
    if not nivs:
        return ""
    rows = "".join('<div class="nl-r"><span class="niv n%s">%s</span><div><b>%s</b><div class="small muted">%s</div></div></div>'
                   % (k, k, E(v.get("nume", "")), E(v.get("descriere", ""))) for k, v in nivs.items())
    return ('<details class="niv-leg"%s><summary>%s</summary><div class="nl">%s</div><p class="small muted nl-n">Nivelul arată de unde vine '
            'informația, nu dacă o știre anume e adevărată. Presa de stat rusă e mereu A4; orice site nou e A3, orice canal Telegram nou e A5. '
            '<a href="/registru/surse.html">Indexul surselor →</a></p></details>' % (" open" if deschis else "", E(titlu), rows))


def stat_rus(publicatie, link):
    """Marcajul „presă de stat rusă” (aceeași listă ca în canalul Telegram, monitor.STATE_MEDIA_*)."""
    if _mon and _mon.state_media(publicatie, link):
        return ' <i class="muted" title="Presă de stat a Federației Ruse">(presă de stat rusă)</i>'
    return ""


# ---------------------------------------------------------------- pagini

def jurisdictii(c):
    """Jurisdicțiile persoanei pentru filtrul din pagina principală: din categoria din registru + listele oficiale citite de monitor."""
    cat = c["categorie"] or ""
    reg = set(REGIMURI_OFICIALE.get(c["id"]) or ())
    out = set()
    if re.search(r"\bUE\b", cat) or "UE" in reg:
        out.add("Desemnare UE")
    if re.search(r"\bSUA\b", cat) or "SUA" in reg:
        out.add("Desemnare SUA")
    if "Desemnare Ucraina" in cat or re.search(r"\bUA\b", cat):
        out.add("Desemnare UA")
    if "Regatul Unit" in cat or "Regatul Unit" in reg:
        out.add("Desemnare Regatul Unit")
    if "Canada" in cat or "Canada" in reg:
        out.add("Desemnare Canada")
    if re.search(r"Elve[țt]ia|SECO", cat) or "Elveția" in reg:
        out.add("Desemnare Elveția")
    if re.search(r"Măsură administrativă|Moldova|\bRM\b", cat):
        out.add("Măsură RM")
    return out


JUR_ETICHETE = [("Desemnare UE", "UE", "UE"), ("Desemnare SUA", "OFAC", "OFAC"), ("Desemnare Regatul Unit", "UK", "UK"),
                ("Desemnare Canada", "Canada", "Canada"), ("Desemnare Elveția", "Elveția", "Elveția"), ("Desemnare UA", "Ucraina", "Ucraina"), ("Măsură RM", "RM", "RM")]


def card_html(c, cuprins, n30, last, chips="", extra=""):
    """Cartela unei persoane/organizații: corp (avatar + text) și subsol (jurisdicții, conexiuni, ultima mențiune, „Vezi fișa →”)."""
    jur = jurisdictii(c) if c in CATALOG else {{"SUA": "Desemnare SUA", "UE": "Desemnare UE", "Canada": "Desemnare Canada", "Regatul Unit": "Desemnare Regatul Unit", "Elveția": "Desemnare Elveția"}.get(r, "") for r in c.get("regimuri", [])}
    badges = "".join('<span class="jb" title="%s">%s</span>' % (E(t), E(b)) for k, t, b in JUR_ETICHETE if k in jur)
    nc = CONN.get(c["id"], 0)
    cx = ('<span class="cx" role="link" tabindex="0" data-href="/persoane/%s/#retea" title="Deschide rețeaua de legături">🔗 %d conexiuni</span>' % (c["id"], nc)) if nc else ""
    lm = '<span class="lm">Ultima mențiune: %s</span>' % fmt_date(last) if last else ""
    return ('<a class="card" href="/persoane/%s/"%s><div class="cb">%s<div><h3>%s</h3><p class="rz">%s</p>%s%s</div></div>'
            '<div class="cf">%s%s<span class="fr">%s<span class="vf">Vezi fișa →</span></span></div></a>'
            % (c["id"], extra, avatar(c), cuprins[0], cuprins[1], chips, "", badges, cx, lm))


CONN = {}


def conn_counts():
    """Numărul de legături per nod, din schema conexiunilor (CX), pentru indicatorul „🔗 X conexiuni” de pe cartele."""
    CONN.clear()
    for l in CX.get("legaturi", []):
        for k in (l["s"], l["t"]):
            CONN[k] = CONN.get(k, 0) + 1


PERS_IDS = set()


def stats_panouri(total30, pers30, art30, orgs=None):
    """Cifrele de pe prima pagină, calculate la fiecare build din date; fiecare cartelă deschide lista de dedesubt."""
    persoane = "".join('<li><a href="/persoane/%s/"><b>%02d.</b> %s</a> <span class="muted small">%s</span></li>'
                       % (c["id"], c["n"], E(c["nume"]), E(c["categorie"])) for c in sorted(CATALOG, key=lambda c: c["n"]))
    mentionate = "".join('<li><a href="/persoane/%s/"><b>%s</b></a> <span class="muted small">%d articole în 30 de zile</span></li>'
                         % (c["id"], E(c["nume"]), n) for n, c in pers30)
    articole = "".join(news_item(x, ps) for x, ps in art30)
    def card(k, n, t):
        return ('<button type="button" class="stat stat-b" data-p="%s" aria-expanded="false"><b>%d</b>%s</button>' % (k, n, t))
    orgs = orgs or []
    organizatii = "".join('<li><a href="/persoane/%s/"><b>%s</b></a> <span class="muted small">%s</span></li>'
                          % (o["id"], E(o["nume"]), E(o["categorie"])) for o in orgs)
    return ('<div class="stats">%s%s%s%s</div>'
            '<div class="stat-p" id="sp-pers" hidden><h3>Persoane din registru (%d)</h3><ol class="plain-l">%s</ol></div>'
            '<div class="stat-p" id="sp-art" hidden><h3>Articole în presă în ultimele 30 de zile (%d)</h3><ul class="news">%s</ul></div>'
            '<div class="stat-p" id="sp-org" hidden><h3>Organizații monitorizate (%d)</h3><ol class="plain-l">%s</ol></div>'
            '<div class="stat-p" id="sp-men" hidden><h3>Persoane menționate în ultimele 30 de zile (%d)</h3><ol class="plain-l">%s</ol></div>'
            '<style>.stat-b{font:inherit;text-align:left;cursor:pointer;color:inherit}.stat-b:hover,.stat-b[aria-expanded=true]{border-color:#818cf8}'
            '.stat-p{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:14px 18px;margin:0 0 14px;max-height:480px;overflow:auto}'
            '.stat-p h3{margin:0 0 8px}.plain-l{margin:0;padding-left:0;list-style:none;columns:2 280px}.plain-l li{padding:2px 0;break-inside:avoid}</style>'
            '<script>(function(){var b=[].slice.call(document.querySelectorAll(".stat-b")),m={pers:"sp-pers",art:"sp-art",men:"sp-men",org:"sp-org"};'
            'b.forEach(function(x){x.onclick=function(){var id=m[x.dataset.p],o=document.getElementById(id).hidden;'
            'Object.keys(m).forEach(function(k){document.getElementById(m[k]).hidden=true});b.forEach(function(y){y.setAttribute("aria-expanded","false")});'
            'if(o){document.getElementById(id).hidden=false;x.setAttribute("aria-expanded","true")}}})})();</script>'
            % (card("pers", len(CATALOG), "persoane"), card("art", len(art30), "articole în presă în ultimele 30 de zile"),
               card("men", len(pers30), "persoane menționate în 30 de zile"), card("org", len(orgs), "organizații / entități active"),
               len(CATALOG), persoane, len(art30), articole, len(orgs), organizatii, len(pers30), mentionate))


def build_index():
    PERS_IDS.update(c["id"] for c in CATALOG)
    cats = sorted({c["categorie"] for c in CATALOG if c["categorie"]})
    jur = {c["id"]: jurisdictii(c) for c in CATALOG}
    jurs = [j for j in ("Desemnare UE", "Desemnare SUA", "Desemnare UA", "Desemnare Regatul Unit", "Desemnare Canada")
            if any(j in v for v in jur.values())]
    cards = []
    for i, c in enumerate(sorted(CATALOG, key=lambda c: c["n"]), 1):
        n30 = count30(c["id"])
        last = MENT[c["id"]][0]["data"] if MENT[c["id"]] else ""
        p = PERS.get(c["id"], {})
        hay = norm(" ".join([c["nume"], c["categorie"], c["rezumat"]] + p.get("variants", [])))
        chips = '<span class="chip">%s</span>' % E(c["categorie"])
        if n30:
            chips += '<span class="chip%s" title="articole din presă care o menționează; același subiect poate apărea în mai multe articole">%d articole / 30 zile</span>' % (" hot" if n30 >= 10 else "", n30)
        cards.append(card_html(c, ("%02d. %s" % (c["n"], E(c["nume"])), E(c["rezumat"])), n30, last, chips,
                               ' data-n="%d" data-hot="%d" data-id="%s" data-cat="%s" data-jur="%s" data-text="%s"'
                               % (i, n30, c["id"], E(c["categorie"]), E("|".join(sorted(jur[c["id"]]))), E(hay))))
    art30, _vz = [], set()
    for x, ps in all_news():
        ps = [(pid, n) for pid, n in ps if pid in PERS_IDS]
        if ps and x.get("data", "") >= LIMITA30 and x.get("link") not in _vz:
            _vz.add(x.get("link"))
            art30.append((x, ps))
    total30 = len({x["link"] for c in CATALOG for x in MENT[c["id"]] if x.get("data", "") >= LIMITA30})
    pers30 = sorted([(count30(c["id"]), c) for c in CATALOG if count30(c["id"])], key=lambda t: (-t[0], t[1]["n"]))
    latest = all_news()[:8]
    rapoarte = reports()
    body = ['<div class="pghead"><div><h1>Persoane sancționate · Republica Moldova</h1>'
            '<p class="muted" style="margin:0">Registrul OSINT (%d fișe), completat automat cu mențiunile găsite de monitorizare.</p></div></div>'
            % len(CATALOG),
            stats_panouri(total30, pers30, art30, ORGS),
            '<div class="tools"><input type="search" id="q" placeholder="Caută un nume, o firmă, un act… (și în textul fișelor)" aria-label="Caută">'
            '<select id="cat" aria-label="Categorie"><option value="">Toate categoriile</option>%s</select>'
            '<select id="jur" aria-label="Jurisdicție / tip sancțiune"><option value="">Toate jurisdicțiile</option>%s</select>'
            '<select id="ord" aria-label="Ordine"><option value="n">Ordinea din registru</option><option value="hot">Cele mai menționate</option></select></div>'
            % ("".join('<option value="%s">%s</option>' % (E(c), E(c)) for c in cats),
               "".join('<option value="%s">%s (%d)</option>' % (E(k), E(t), sum(1 for v in jur.values() if k in v))
                       for k, t, _b in JUR_ETICHETE if any(k in v for v in jur.values()))),
            '<p id="info" class="muted small"></p><div class="grid" id="grid">%s</div>' % "".join(cards)]
    if latest:
        body.append('<h2>Ultimele știri</h2><ul class="news">%s</ul><p><a href="/stiri.html">Toate știrile →</a></p>'
                    % "".join(news_item(x, ps) for x, ps in latest))
    if rapoarte:
        r = rapoarte[0]
        body.append('<h2>Ultimul sumar</h2><p><a href="/rapoarte/%s.html">%s</a> · <a href="/rapoarte/">toate sumarele</a></p>'
                    % (r["slug"], E(r["titlu"])))
    # propunerile de persoane noi NU apar pe site: merg doar în canalul de ciorne (Telegram)
    body.append("<script>%s</script>" % INDEX_JS)
    write("index.html", page("Persoane", "".join(body), "Catalogul persoanelor sancționate"))


INDEX_JS = r"""
(function(){var q=document.getElementById('q'),cat=document.getElementById('cat'),jur=document.getElementById('jur'),ord=document.getElementById('ord'),
grid=document.getElementById('grid'),info=document.getElementById('info'),cards=[].slice.call(grid.children),full=null,loading=false;
function norm(s){return (s||'').normalize('NFKD').replace(/[̀-ͯ]/g,'').toLowerCase()}
function run(){var t=norm(q.value.trim()),c=cat.value,jv=jur.value,shown=0,inText=0;
 if(t.length>2&&!full&&!loading){loading=true;fetch('/cautare.json').then(function(r){return r.json()}).then(function(j){full={};for(var k in j)full[k]=norm(j[k]);run()})}
 cards.forEach(function(el){var ok=(!c||el.dataset.cat===c)&&(!jv||('|'+el.dataset.jur+'|').indexOf('|'+jv+'|')>=0),hit=!t||el.dataset.text.indexOf(t)>=0;
  if(!hit&&t.length>2&&full&&full[el.dataset.id]&&full[el.dataset.id].indexOf(t)>=0){hit=true;inText++}
  ok=ok&&hit;el.classList.toggle('hidden',!ok);if(ok)shown++});
 info.textContent=(t||c||jv)?(shown+' rezultate'+(inText?' ('+inText+' găsite în textul fișelor)':'')):'';}
function sort(){var k=ord.value;cards.sort(function(a,b){return k==='hot'?(b.dataset.hot-a.dataset.hot)||(a.dataset.n-b.dataset.n):a.dataset.n-b.dataset.n});
 cards.forEach(function(el){grid.appendChild(el)})}
q.addEventListener('input',run);cat.addEventListener('change',run);jur.addEventListener('change',run);ord.addEventListener('change',sort);
document.addEventListener('click',function(e){var x=e.target.closest&&e.target.closest('.cx');if(x){e.preventDefault();e.stopPropagation();location.href=x.dataset.href}});
document.addEventListener('keydown',function(e){var x=e.target.classList&&e.target.classList.contains('cx');if(x&&(e.key==='Enter'||e.key===' ')){e.preventDefault();location.href=e.target.dataset.href}});})();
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


def legaturi_interne(profil):
    """Numele care devin linkuri pe profilurile organizațiilor și organizațiile afișate pe profilul fiecărei persoane."""
    if profil.NUME_LINK:
        return
    nume = []
    for c in CATALOG + CONEXE + ORGS:
        nume.append((c["nume"], c["id"]))
        if c["nume"].endswith("î"):  # „Iurie Neculițî” apare și ca „Iurie Neculiți”
            nume.append((c["nume"][:-1] + "i", c["id"]))
        m = re.search("„([^”/]+)(?:/[^”]*)?”", c["nume"]) if c in ORGS else None
        if m:  # formele scurte din texte: Partidul „Renaștere”, blocul „Victorie”, mișcarea „Uniunea Populară a Găgăuziei”
            for f in ("Partidul", "Partidului", "Blocul", "Blocului", "Mișcarea", "Mișcării", "Fundația", "Fundației"):
                for g in (f, f.lower()):
                    nume.append(("%s „%s”" % (g, m.group(1)), c["id"]))
        if c in CATALOG + CONEXE:  # variantele românești ale numelui, cu prenume și nume
            nume += [(v, c["id"]) for v in PERS.get(c["id"], {}).get("variants", []) if len(v.split()) >= 2 and not re.search("[а-яА-Я]", v)]
    profil.NUME_LINK[:] = nume
    ids = {c["id"] for c in CATALOG + CONEXE}
    for o in ORGS:
        rol = dict(o.get("roluri") or {}, **{x["t"]: x["r"] for x in o.get("legaturi", [])})
        for pid in list(dict.fromkeys(o.get("legat_de", []) + [x["t"] for x in o.get("legaturi", [])])):
            if pid in ids:
                profil.ORG_LEG.setdefault(pid, []).append((o["id"], o["nume"], rol.get(pid, "legătură menționată în fișa organizației")))


def build_person(i, c, conex=False, org=False):
    import profil
    profil.CONT_CSS = CONT_CSS % {"r": ".ct"}
    legaturi_interne(profil)
    pid, p = c["id"], PERS.get(c["id"], {})
    cx = CX
    ms = MENT[pid]
    ru = next((v for v in p.get("variants", []) if re.search("[а-яА-Я]", v)), None)
    rows = (['<li><b>%s</b> (organizație): %s</li>' % (E(c["nume"]), registre(c["nume"], ru))] if org else
            ['<li><b>%s</b> (persoană): %s</li>' % (E(c["nume"]), registre(c["nume"], ru, persoana=True))])
    ents = {e["id"]: e for e in ENT.get("entitati", [])}
    seen = set()
    for l in cx.get("legaturi", []):
        if l["s"] == pid and ents.get(l["t"], {}).get("tip") == "juridica" and l["t"] not in seen:
            seen.add(l["t"])
            e = ents[l["t"]]
            rows.append('<li><b>%s</b>%s: %s</li>' % (E(e["nume"]), "" if l.get("d") else ' <span class="muted">(legătură indirectă)</span>', registre(*ent_cautare(e))))
    fp = os.path.join(CONT, "fise", pid + ".html")
    doc = open(fp, encoding="utf-8").read() if os.path.exists(fp) else ""
    body = profil.build(i, len(ORGS if org else (CONEXE if conex else CATALOG)), c, p, ms, count30(pid), cx, doc, avatar(c, True), news_item, rows,
                        DISCLAIMER, AZI, subiecte=subiecte_p(pid), conex=conex or org, org=org,
                        bio=c.get("biografie"), conturi=conturi_html(c.get("conturi"), "ct-t"),
                        regimuri_liste=sorted(set(REGIMURI_OFICIALE.get(pid) or ()) | set(p.get("regimuri_extra") or ())), presa_ev=evenimente_presa(pid))
    write("persoane/%s/index.html" % pid, page(c["nume"], body, c["rezumat"]))


BAR = ('<div id="topbar-osint" style="position:sticky;top:0;z-index:99;background:linear-gradient(120deg,#0b1020,#171847 70%%,#312e81);'
       'color:#fff;font:500 14px Inter,system-ui,sans-serif;padding:9px 18px;display:flex;gap:18px;flex-wrap:wrap;align-items:center;'
       'box-shadow:0 6px 20px -12px rgba(15,23,42,.6)"><a style="color:#fff!important;font-weight:700;text-decoration:none" href="/">← %s</a>%s</div>')
import profil  # noqa: E402
import sincron  # noqa: E402
THEME = '<link rel="stylesheet" href="/fonturi.css"><style>%s</style><script>%s</script>' % (DOC_CSS, profil.CRON_JS)


def tema(doc):
    """Aplică tema site-ului peste un document importat (după stilurile lui, ca să aibă prioritate)."""
    if "</head>" in doc:
        return doc.replace("</head>", THEME + "</head>", 1)
    if re.search(r"<body\b", doc):
        return re.sub(r"(<body[^>]*>)", lambda m: THEME + m.group(1), doc, count=1)
    return doc.replace('<div id="topbar-osint"', THEME + '<div id="topbar-osint"', 1)


BIO_NOTA = ("Parcursul public al persoanei, cu accent pe faptele care i se reproșează. Punctele marcate „acuzare” redau "
            "afirmațiile procurorilor, hotărârile nedefinitive sau motivarea autorităților care au impus sancțiunile; "
            "până la o hotărâre definitivă, persoana este prezumată nevinovată. Punctele marcate „condamnare definitivă” "
            "redau hotărâri rămase definitive.")


def bio_fisa(doc, bio):
    """Pune secțiunea „Biografie cronologică și acuzații” în fișă, după datele de identificare (prima secțiune)."""
    if not bio or 'id="bio"' in doc:
        return doc
    chip = ('<span style="display:inline-block;font:700 12px/1.4 system-ui,sans-serif;padding:2px 9px;border-radius:999px;'
            'margin-left:6px;vertical-align:1px;%s">%s</span>')
    ev = "".join(
        '<div class="event"><strong>%s</strong>%s<p>%s</p><p class="source">Sursa: %s</p></div>'
        % (E(b.get("data", "")),
           chip % ("background:#7f1d1d;color:#fff", "condamnare definitivă") if b.get("condamnare")
           else (chip % ("background:#fde2e2;color:#9f1239", "acuzare") if b.get("acuzare") else ""),
           E(b.get("text", "")),
           " · ".join('<a class="source-link" href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (E(x["url"]), E(x["titlu"]))
                      for x in b.get("surse", [])))
        for b in bio)
    sec = '<section class="panel" id="bio"><h2>Biografie cronologică și acuzații</h2><p>%s</p>%s</section>' % (E(BIO_NOTA), ev)
    i = doc.find("</section>")
    if i < 0:
        return doc
    doc = doc[:i + 10] + sec + doc[i + 10:]
    return re.sub(r"(<nav>\s*<a [^>]*>.*?</a>)", lambda m: m.group(1) + '<a href="#bio">Biografie cronologică și acuzații</a>', doc, count=1, flags=re.S)


CONT_NOTA = ("Conturile publice ale persoanei înseși (nu ale susținătorilor, ale partidului sau ale presei). "
             "„Confirmat”: adresa este dată de site-ul oficial al persoanei sau de o sursă de încredere. "
             "„Probabil”: canal public cu numele persoanei, fără confirmare independentă; atribuirea trebuie tratată cu prudență. "
             "Canalele Telegram din listă sunt citite de monitorizare, iar postările lor apar la Presă.")


# Același aspect în fișă și pe profil; pe telefon fiecare cont devine un card (fără tabel lat).
NIV_CSS = (".niv{display:inline-block;font:700 10.5px/1.5 system-ui,sans-serif;padding:0 6px;border-radius:6px;color:#fff!important;"
           "vertical-align:1px;letter-spacing:.02em;cursor:help;text-decoration:none}.niv.nA1{background:#15803d}.niv.nA2{background:#1d4ed8}"
           ".niv.nA3{background:#64748b}.niv.nA4{background:#b91c1c}.niv.nA5{background:#7c3aed}"
           ".niv-leg{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:10px 14px;margin:10px 0 14px}"
           ".niv-leg summary{cursor:pointer;font-weight:600;font-size:14px}.niv-leg .nl{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px 18px;margin-top:10px}"
           ".nl-r{display:flex;gap:9px;align-items:flex-start;line-height:1.35}.nl-r .niv{flex:none;margin-top:2px;font-size:12px;padding:1px 7px}.nl-n{margin:10px 0 0}")
CONT_CSS = ("%(r)s .cv{display:inline-block;white-space:nowrap;font:700 12px/1.4 system-ui,sans-serif;padding:2px 9px;border-radius:999px}"
            "%(r)s th{white-space:nowrap}%(r)s td:first-child{white-space:nowrap}%(r)s td a{word-break:break-word}"
            "%(r)s .small{font-size:12.5px}%(r)s .muted{color:#64748b}"
            "@media(max-width:700px){%(r)s thead{display:none}%(r)s table,%(r)s tbody,%(r)s tr,%(r)s td{display:block;width:auto}"
            "%(r)s tr{padding:10px 0;border-top:1px solid #e2e8f0}%(r)s td{border:0!important;padding:2px 0!important;white-space:normal!important}"
            "%(r)s td:nth-child(3),%(r)s td:nth-child(4){display:inline-block;margin-right:8px}}")


def conturi_html(rec, cls="conturi"):
    """Tabelul conturilor proprii, același în fișă și pe profil."""
    if not rec:
        return ""
    rows = "".join(
        '<tr><td><b>%s</b>%s</td><td><a href="%s" rel="noopener noreferrer" target="_blank">%s</a><div class="small muted">%s</div></td>'
        '<td><span class="cv" style="%s">%s</span></td><td>%s%s</td><td class="small">%s</td></tr>'
        % (E(x["platforma"]), ' <span class="muted small">(%s)</span>' % E({"emisiune": "emisiunea sa", "site": "site"}.get(x.get("rol"), ""))
           if x.get("rol") in ("emisiune", "site") else "",
           E(x["url"]), E(x.get("nume") or x["url"]), E(x.get("dovada", "")),
           "background:#dcfce7;color:#166534" if x.get("verificare") == "confirmat" else "background:#fef3c7;color:#92400e",
           E(x.get("verificare", "")),
           E(x.get("stare", "")), (" · %s abonați" % format(x["abonati"], ",").replace(",", ".")) if x.get("abonati") else "",
           " · ".join(('<a href="%s" rel="noopener noreferrer" target="_blank">%s</a>' % (E(y["url"]), E(y["titlu"])))
                     if y.get("url") else E(y["titlu"]) for y in x.get("surse", [])))
        for x in rec.get("conturi", []))
    tab = ('<div class="table-wrap"><table class="%s"><thead><tr><th>Platformă</th><th>Cont</th><th>Verificare</th><th>Stare</th><th>Sursa</th></tr></thead>'
           '<tbody>%s</tbody></table></div>' % (cls, rows)) if rows else ""
    nota = '<p>%s</p>' % E(rec["nota"]) if rec.get("nota") else ""
    return tab + nota


def conturi_fisa(doc, rec):
    """Pune secțiunea „Conturi Telegram și rețele sociale proprii” în fișă, după biografie (sau după prima secțiune)."""
    if not rec or 'id="conturi"' in doc:
        return doc
    sec = ('<section class="panel" id="conturi"><h2>Conturi Telegram și rețele sociale proprii</h2><p>%s</p>%s'
           '<style>%s</style></section>' % (E(CONT_NOTA), conturi_html(rec), CONT_CSS % {"r": "#conturi"}))
    i = doc.find('</section>', doc.find('id="bio"')) if 'id="bio"' in doc else doc.find("</section>")
    if i < 0:
        return doc
    doc = doc[:i + 10] + sec + doc[i + 10:]
    return re.sub(r"(<nav>\s*<a [^>]*>.*?</a>(?:<a href=\"#bio\">[^<]*</a>)?)",
                  lambda m: m.group(1) + '<a href="#conturi">Conturi Telegram și rețele sociale</a>', doc, count=1, flags=re.S)


PRESA_FISA = 25  # câte subiecte de presă intră în fișă (toate sunt pe pagina persoanei, la Cronologie și Presă)
PRESA_NOTA = ("Completat automat la fiecare actualizare a monitorizării, cu subiectele de presă care o menționează pe persoană "
              "(același subiect din mai multe publicații apare o singură dată). Titlurile redau publicațiile, nu constatări ale registrului; "
              "până la o hotărâre definitivă, persoana este prezumată nevinovată. Postările Telegram sunt marcate „neverificat”.")


def presa_fisa(doc, c):
    """Pune secțiunea „Evoluții recente din presă” în fișă, după biografie/conturi (sau după prima secțiune)."""
    import profil
    ev = evenimente_presa(c["id"])
    if not ev or 'id="presa-recenta"' in doc:
        return doc
    rows = "".join('<div class="event"><strong>%s</strong> <a class="source-link" href="%s" rel="noopener noreferrer" target="_blank">%s</a>'
                   '<p class="source">Sursa: %s</p></div>' % (fmt_date(e["d"]), E(e["link"]), E(e["t"]), profil.presa_meta(e))
                   for e in ev[:PRESA_FISA])
    mai = ('<p><a href="/persoane/%s/#presa">Toate cele %d subiecte de presă pe pagina persoanei →</a></p>' % (c["id"], len(ev))
           if len(ev) > PRESA_FISA else "")
    sec = ('<section class="panel" id="presa-recenta"><h2>Evoluții recente din presă</h2><p>%s Ultima actualizare: %s.</p>%s%s<style>%s</style></section>'
           % (E(PRESA_NOTA), AZI.strftime("%d.%m.%Y %H:%M"), rows, mai, NIV_CSS))
    for ancora in ('id="conturi"', 'id="bio"', ""):
        if not ancora or ancora in doc:
            i = doc.find("</section>", doc.find(ancora) if ancora else 0)
            break
    if i < 0:
        return doc
    doc = doc[:i + 10] + sec + doc[i + 10:]
    return re.sub(r"(<nav>\s*<a [^>]*>.*?</a>(?:<a href=\"#bio\">[^<]*</a>)?(?:<a href=\"#conturi\">[^<]*</a>)?)",
                  lambda m: m.group(1) + '<a href="#presa-recenta">Evoluții recente din presă</a>', doc, count=1, flags=re.S)


_INITIALE = re.compile(r'<div style="width:140px;height:140px;border-radius:12px;background:#dfe8f3;[^"]*">[^<]{1,4}</div>')


def portret_fisa(doc, c):
    """Fotografia/sigla aprobată ajunge și în fișa completă (fișele automate aveau doar inițialele, ex. „AO”)."""
    if not (PORTRETE and c.get("portret")) or "data-portret" in doc:
        return doc
    fit = "contain;background:#fff" if c.get("logo") else "cover"
    img = ('<img data-portret alt="%s" src="/portrete/%s" style="width:140px;height:140px;border-radius:12px;object-fit:%s;flex:0 0 140px">'
           % (E(("Sigla: " if c.get("logo") else "Fotografie: ") + c["nume"]), E(c["portret"]), fit))
    return _INITIALE.sub(lambda m: img, doc, count=1)


def _txt(doc):
    return norm(html.unescape(re.sub(r"<[^>]+>", " ", doc)))


def _are(txt, v):
    """Valoarea (sau partea ei principală) apare deja în textul fișei?"""
    v = norm(v)
    cap = re.split(r"[;,(]", v)[0].strip()
    return bool(v) and (v in txt or (len(cap) > 3 and cap in txt))


def completari_fisa(doc, c):
    """Datele aprobate în canalul de ciorne („Date lipsă”, „Ajută la fișă”) care nu sunt încă scrise în fișă:
    data/locul nașterii, cetățenia, regimurile suplimentare, datele de identificare ale organizațiilor și sursele.
    Până acum apăreau doar pe pagina persoanei, nu și în fișa completă."""
    p = PERS.get(c["id"], {})
    txt = _txt(doc)
    rows = []
    for k, lab in (("birth_date", "Data nașterii"), ("birth_place", "Locul nașterii"), ("citizenship", "Cetățenie")):
        if p.get(k) and not _are(txt, p[k]):
            rows.append((lab, p[k]))
    extra = [r for r in (p.get("regimuri_extra") or []) if not _are(txt, r.split(" (")[0])]
    if extra:
        rows.append(("Alte regimuri de sancțiuni (liste oficiale)", ", ".join(extra)))
    for lab, v in c.get("date_identificare") or []:
        if lab not in ("Denumire", "Sancțiuni") and v and not _are(txt, v):
            rows.append((lab, v))
    surse = [u for u in (p.get("sources") or []) if u.startswith("http") and u not in doc and E(u) not in doc]
    if not rows and not surse:
        return doc
    tab = ("<table><thead><tr><th>Indicator</th><th>Date</th></tr></thead><tbody>%s</tbody></table>"
           % "".join("<tr><td>%s</td><td>%s</td></tr>" % (E(a), E(v)) for a, v in rows)) if rows else ""
    lst = ("<p><strong>Surse adăugate:</strong></p><ul>%s</ul>"
           % "".join('<li><a class="source-link" href="%s" rel="noopener noreferrer" target="_blank">%s</a></li>' % (E(u), E(domain(u))) for u in surse)) if surse else ""
    sec = ('<section class="panel" id="completari"><h2>Date completate după verificare</h2><p>Date și surse aprobate după întocmirea fișei '
           '(din listele oficiale, din căutările zilnice și din răspunsurile trimise în canalul de lucru). Fiecare a fost verificată înainte de aprobare.</p>%s%s</section>'
           % (tab, lst))
    i = doc.find("</section>")
    if i < 0:
        return doc
    doc = doc[:i + 10] + sec + doc[i + 10:]
    return re.sub(r"(<nav>\s*<a [^>]*>.*?</a>)", lambda m: m.group(1) + '<a href="#completari">Date completate după verificare</a>', doc, count=1, flags=re.S)


def antet_fisa(doc, c):
    """Fișele generate automat: primul paragraf din antet = rezumatul de pe card și din profil (același text peste tot);
    descrierea din liste rămâne dedesubt, dacă spune altceva."""
    if "Fișă generată automat" not in doc or not c.get("rezumat"):
        return doc
    m = re.search(r'(<div class="profile">.*?<h3>.*?</h3>)<p>(.*?)</p>', doc, re.S)
    if not m or norm(c["rezumat"]) == norm(html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))):
        return doc
    rest = norm(html.unescape(m.group(2)))
    vechi = "" if rest and rest[:50] in norm(c["rezumat"]) else "<p>%s</p>" % m.group(2)
    return doc[:m.start()] + m.group(1) + "<p>%s</p>%s" % (E(c["rezumat"]), vechi) + doc[m.end():]


def build_fisa(c):
    src = os.path.join(CONT, "fise", c["id"] + ".html")
    with open(src, encoding="utf-8") as fh:
        doc = fh.read()
    doc = portret_fisa(doc, c)
    doc = antet_fisa(doc, c)
    doc = completari_fisa(doc, c)
    doc = bio_fisa(doc, c.get("biografie"))
    doc = conturi_fisa(doc, c.get("conturi"))
    doc = presa_fisa(doc, c)
    if not PORTRETE:
        doc = re.sub(r'<img data-portret[^>]*>',
                     '<div style="width:140px;height:140px;border-radius:12px;background:#dfe8f3;display:flex;'
                     'align-items:center;justify-content:center;font:700 36px system-ui;color:#5b6f86">%s</div>'
                     % E(initials(c["nume"])), doc, count=1)
    bar = BAR % (E(TITLU), '<a style="color:#cfe0f3!important" href="/persoane/%s/">%s și știrile recente</a>' % (c["id"], "Pagina organizației" if c.get("organizatie") else "Pagina persoanei"))
    doc = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + bar, doc, count=1)
    doc = doc.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">', 1)
    write("fise/%s.html" % c["id"], tema(doc))


def all_news():
    """Toate știrile, o singură dată fiecare, cu persoanele menționate."""
    by = {}
    names = {c["id"]: c["nume"] for c in CATALOG + CONEXE + ORGS}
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
    opts = "".join('<option value="%s">%s</option>' % (c["id"], E(c["nume"])) for c in sorted(CATALOG + CONEXE + ORGS, key=lambda c: c["nume"]))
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
            '<div class="tools"><select id="p"><option value="">Toate persoanele</option>%s</select></div>@@LEGENDA@@%s'
            '<script>document.getElementById("p").addEventListener("change",function(){var v=this.value;'
            'document.querySelectorAll("li[data-p]").forEach(function(li){li.classList.toggle("hidden",!!v&&(" "+li.dataset.p+" ").indexOf(" "+v+" ")<0)});'
            'document.querySelectorAll("main h2").forEach(function(h){var ul=h.nextElementSibling;'
            'h.classList.toggle("hidden",!ul.querySelector("li:not(.hidden)"))})});</script>'
            % (len(news), opts, "".join(groups) or '<p class="muted">Nicio știre încă.</p>'))
    write("stiri.html", page("Știri", body.replace("@@LEGENDA@@", niv_legenda("Ce înseamnă insignele A1–A5 de lângă surse", deschis=False))))


def build_trend():
    """Pagina comparativă: cine e mai vizat de știri și în ce ton, pe perioade și pe săptămâni; știrile și sursele
    pe fiecare ton, reclasificarea lor de către tine și lista „De antrenat” (știrile cu încredere scăzută)."""
    pers = [(c, False) for c in sorted(CATALOG, key=lambda c: c["n"])] + [(c, True) for c in CONEXE] + [(c, 2) for c in ORGS]
    sapt = ton.saptamani(AZI, 12)
    date, randuri, art, idx = {}, [], [], {}
    for c, conex in pers:
        pts = []
        for x in subiecte_p(c["id"]):
            if not x.get("data") or ton.propriu(x, c["nume"]) or not x.get("link"):
                continue
            t, cuv, src = ton.ton_det(x)
            l = x["link"]
            if l not in idx:
                idx[l] = len(art)
                pubs = [[x.get("publicatie") or domain(l), l, 1 if stat_rus(x.get("publicatie", ""), l) else 0, nivel(x.get("publicatie", ""), l)]]
                for y in (x.get("_alte") or [])[:8]:
                    pubs.append([y.get("publicatie") or domain(y.get("link", "")), y.get("link", ""),
                                 1 if stat_rus(y.get("publicatie", ""), y.get("link", "")) else 0, nivel(y.get("publicatie", ""), y.get("link", ""))])
                su, na, es = ton.etichete(x)
                art.append({"l": l, "t": x.get("titlu", ""), "o": x.get("titlu_original", ""), "d": x["data"][:10], "u": pubs,
                            "k": t, "s": src, "w": ", ".join(dict.fromkeys(cuv))[:90], "c": round(ton.incredere(x), 2),
                            "tg": 1 if (x.get("neverificat") or x.get("tip") == "telegram") else 0, "n": [],
                            "su": su, "na": na, "es": es})
            a = art[idx[l]]
            if c["nume"] not in a["n"]:
                a["n"].append(c["nume"])
            pts.append((x["data"][:10], t, idx[l]))
        date[c["id"]] = {"n": c["nume"], "x": 2 if conex == 2 else (1 if conex else 0), "d": [[d, t, i] for d, t, i in pts]}
        w = ton.pe_saptamani([(d, t) for d, t, _ in pts], AZI, 12)
        randuri.append((sum(x["neg"] for x in w[-5:]), sum(x["neg"] + x["neu"] + x["poz"] for x in w), c, conex, w))
    randuri.sort(key=lambda r: (-r[0], -r[1], r[2]["nume"]))
    mx = max([x["neg"] for r in randuri for x in r[4]] + [1])
    ramp = ["#fbe3e3", "#f6bcbc", "#ef9191", "#e46262", "#d63c3d", "#b42324"]  # roșu, de la puțin la mult (doar negative)

    def cel(x, nume):
        fin = x["s"] + dt.timedelta(days=6)
        tip = "%s · %s–%s: %d negative, %d neutre, %d pozitive" % (nume, x["s"].strftime("%d.%m"), fin.strftime("%d.%m"), x["neg"], x["neu"], x["poz"])
        if not x["neg"]:
            bg, fg = ("#f1f5f9" if (x["neu"] or x["poz"]) else "#fff"), "#94a3b8"
            txt = "·" if (x["neu"] or x["poz"]) else ""
        else:
            k = min(len(ramp) - 1, int((len(ramp) - 1) * x["neg"] / mx + 0.999)) if mx > 1 else len(ramp) - 2
            bg, fg, txt = ramp[k], ("#fff" if k >= 3 else "#7f1d1d"), str(x["neg"])
        return '<td class="c" style="background:%s;color:%s" data-tip="%s" tabindex="0">%s</td>' % (bg, fg, E(tip), txt)

    hm = "".join('<tr><td><a href="/persoane/%s/">%s</a>%s</td>%s<td class="n">%d</td></tr>'
                 % (c["id"], E(c["nume"]), ' <span class="chip">organizație</span>' if conex == 2 else (' <span class="chip">conex</span>' if conex else ""),
                    "".join(cel(x, c["nume"]) for x in w), tot)
                 for _, tot, c, conex, w in randuri if tot)
    fara = [c["nume"] for _, tot, c, _, _ in randuri if not tot]
    nm, na = len(ton.MANUAL), len(ton.AI)
    body = ('<h1>Trendul știrilor pe persoane</h1>'
            '<p class="muted">Cine este mai vizat de presă într-o anumită perioadă și în ce ton. Se numără <b>subiectele</b> găsite de monitorizare '
            '(același subiect în mai multe publicații sau în română și rusă o singură dată), fără postările din canalele proprii ale persoanei.</p>'
            '<div class="note"><b>Cum se stabilește tonul:</b> întâi contează <b>corectarea ta</b>; apoi <b>unitatea de analiză</b>, care citește titlurile '
            'având corectările tale ca exemple (prinde și ironia, sarcasmul); la știrile pe care nu le-a citit, <b>cuvintele-cheie</b> din titlu '
            'și expresiile învățate din corectările tale. Apasă pe un număr din tabel ca să vezi știrile și sursele; la o știre apeși <b>Edit</b>, '
            'alegi tonul, subiectele și narativele, apoi <b>Save</b>. Corectările se adună pe acest dispozitiv și pleacă spre învățare cu butonul '
            '<b>„Trimite spre învățare”</b> de jos. Încrederea e spusă în cuvinte: aproape sigur (&gt;90%%), foarte probabil (75–90%%), '
            'probabil (55–75%%), șanse egale (45–55%%), puțin probabil (20–45%%), foarte puțin probabil (&lt;20%%). '
            'Până acum: %d corectări ale tale, %d știri citite de unitatea de analiză.</div>'
            '<h2>Clasament pe perioadă</h2><div class="tr-per" role="group" aria-label="Perioada">'
            '<button class="yr" data-z="7">7 zile</button><button class="yr on" data-z="30">30 de zile</button>'
            '<button class="yr" data-z="90">90 de zile</button><button class="yr" data-z="0">Toată perioada</button>'
            '<label class="small muted" style="margin-left:8px"><input type="checkbox" id="trx" checked> include persoanele conexe și organizațiile</label></div>'
            '@@NIVELURI@@'
            '<div class="tr-leg"><span><i class="tr-neg"></i>negative</span><span><i class="tr-neu"></i>neutre</span><span><i class="tr-poz"></i>pozitive</span></div>'
            '<div class="tr-wrap"><table class="tr-t"><thead><tr><th>#</th><th>Persoană</th><th>Distribuție</th><th class="n">Negative</th>'
            '<th class="n">Neutre</th><th class="n">Pozitive</th><th class="n">Total</th><th class="n" title="de la −100 (toate negative) la +100 (toate pozitive)">Indice ton</th></tr></thead>'
            '<tbody id="trb"></tbody></table></div><p class="muted small" id="tri"></p>'
            '<div id="trd" class="tr-det" hidden></div>'
            '<h2>Surse pe ton</h2><p class="muted small">Câte subiecte a publicat fiecare sursă în perioada aleasă, pe ton (o știre preluată de mai multe '
            'publicații contează la fiecare). Apasă pe un număr ca să vezi știrile.</p>@@LEGENDA@@'
            '<div class="tr-wrap"><table class="tr-t"><thead><tr><th>Sursă</th><th>Distribuție</th><th class="n">Negative</th><th class="n">Neutre</th>'
            '<th class="n">Pozitive</th><th class="n">Total</th></tr></thead><tbody id="trs"></tbody></table></div>'
            '<p class="small"><button class="yr" id="trsm" hidden>Arată toate sursele</button></p>'
            '<h2>Narative și subiecte</h2><p class="muted small">Narativele de propagandă promovate de știri și postări (nu cele relatate critic), '
            'judecate din perspectiva <b>societății</b> (ce rău îi fac ei), nu a persoanei: persoana e prezumată nevinovată până la o condamnare definitivă. '
            'și subiectele lor, în perioada aleasă. Le propune unitatea de analiză, după exemplele tale; le corectezi la fiecare știre, la „Subiecte și narative”. '
            'Apasă pe un număr ca să vezi știrile.</p>'
            '<div class="tr-2col"><div class="tr-wrap"><table class="tr-t"><thead><tr><th>Narativ</th><th class="n">Știri</th></tr></thead><tbody id="trn"></tbody></table></div>'
            '<div class="tr-wrap"><table class="tr-t"><thead><tr><th>Subiect</th><th class="n">Neg.</th><th class="n">Neutre</th><th class="n">Poz.</th></tr></thead><tbody id="trsu"></tbody></table></div></div>'
            '<h2>De antrenat: știri cu încredere scăzută</h2><p class="muted small">Știrile la care alegerea tonului e cea mai nesigură, cele mai nesigure '
            'primele (în perioada aleasă). Tonul cel mai probabil e preselectat: confirmă-l sau corectează-l, verifică subiectele și narativele '
            '(<b>Edit</b>) și apasă <b>Save</b>. Și confirmările ajută: devin exemple pentru unitatea de analiză.</p>'
            '<div class="tr-wrap"><table class="tr-t tr-ant"><thead><tr><th>Persoană</th><th>Data</th><th class="n">Încredere</th><th>Cel mai probabil</th>'
            '<th>Știre</th><th>Ton corect</th><th>Subiecte și narative</th><th></th></tr></thead><tbody id="tra"></tbody></table></div>'
            '<p class="small"><button class="yr" id="tram" hidden>Arată mai multe</button></p>'
            '<h2>Știri negative pe săptămâni · ultimele 12</h2>'
            '<p class="muted small">Fiecare celulă = numărul de subiecte negative din săptămâna respectivă (luni–duminică); cu cât mai închisă, cu atât mai multe. '
            '„·” = doar știri neutre sau pozitive. Ordonat după știrile negative din ultimele 5 săptămâni. (Tabelul acesta se actualizează după '
            'ce corectările trimise ajung pe site.)</p>'
            '<div class="tr-wrap"><table class="tr-t tr-hm"><thead><tr><th>Persoană</th>%s<th class="n">Total</th></tr></thead><tbody>%s</tbody></table></div>'
            '%s<div id="trbar" class="tr-bar2" hidden></div><script>window.__TR=%s;</script><script>%s</script><script>%s</script>'
            % (nm, na, "".join('<th class="c">%s</th>' % w.strftime("%d.%m") for w in sapt), hm,
               '<p class="muted small">Fără știri în ultimele 12 săptămâni: %s.</p>' % E(", ".join(fara)) if fara else "",
               json.dumps({"azi": AZI.date().isoformat(), "repo": SET.get("repo") or "dariarussu1-lab/monitor-sanctiuni",
                           "p": date, "a": art, "et": ton.ETICHETE, "mk": _manual_issue(),
                           "nv": {k: "%s · %s" % (k, v.get("nume", "")) for k, v in ((_mon._niv_cfg()["cfg"].get("niveluri") or {}) if _mon else {}).items()}}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"),
               TREND_JS, ton.JS))
    nivs = ((_mon._niv_cfg()["cfg"].get("niveluri") or {}) if _mon else {})
    body = body.replace("@@LEGENDA@@", niv_legenda()).replace("@@NIVELURI@@", ('<div class="tr-per" role="group" aria-label="Nivelul sursei"><span class="small muted">Nivelul sursei:</span>'
                        + "".join('<button class="yr on" data-nv="%s" title="%s">%s · %s</button>' % (k, E(v.get("descriere", "")), k, E(v.get("nume", "")))
                                  for k, v in nivs.items())
                        + '<span class="small muted" style="margin-left:6px">O știre rămâne dacă cel puțin o publicație care o relatează '
                          'e dintr-un nivel ales.</span></div>') if nivs else "")
    write("trend/index.html", page("Trend știri", body, "Trendul știrilor negative și pozitive pe persoane"))


TREND_JS = r"""
(function(){var T=window.__TR,A=T.a,tb=document.getElementById('trb'),info=document.getElementById('tri'),cx=document.getElementById('trx'),z=30,
det=document.getElementById('trd'),bar=document.getElementById('trbar'),F=null,antN=20,srcAll=false,ed={},barAscuns=false,detN=40,IP=null;
var C={neg:'#d63c3d',neu:'#b8bfca',poz:'#2370cd'},NM={neg:'negative',neu:'neutre',poz:'pozitive'},ET={neg:'Negativ',neu:'Neutru',poz:'Pozitiv'},
ETF={neg:'negativ',neu:'neutru',poz:'pozitiv',auto:'auto'};
function ld(k){try{return JSON.parse(localStorage.getItem(k)||'{}')||{}}catch(e){return {}}}
function sv(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}}
var pend=ld('tonCorecturi'),sent=ld('tonTrimise'),noi=ld('tonEticheteNoi'),now=Date.now(),byL={};A.forEach(function(a,i){byL[a.l]=i});
// etichetele adăugate de tine („Adaugă nou”) apar în liste până ajung pe site
['subiecte','narative'].forEach(function(k){(noi[k]||[]).forEach(function(e){if(T.et[k].indexOf(e)<0)T.et[k].push(e)})});
// trimise deja: dispar când ajung pe site (T.mk = corectările de pe site, cu numărul trimiterii) sau după o zi
var MK=T.mk||{};for(var l in sent){var i=byL[l],q=sent[l],a=i!=null?A[i]:null,m=MK[l],ok=m!=null&&(m>=(q.iss||0)||(!m&&now-q.ts>6e5));
 if(!ok&&a)ok=(!q.t||((q.t==='auto')?a.s!=='m':(a.s==='m'&&a.k===q.t)))&&(!(q.su||q.na)||a.es==='m');if(ok||now-q.ts>864e5)delete sent[l]}
// trimise prin vechiul formular GitHub (fără număr de issue): nu au ajuns, revin la „netrimise”
for(var l3 in sent){if(!sent[l3].iss&&byL[l3]!=null){var q3=sent[l3];pend[l3]={t:q3.t,su:q3.su,na:q3.na,ts:q3.ts};delete sent[l3]}}
for(var l2 in pend){if(byL[l2]==null)delete pend[l2]}sv('tonTrimise',sent);sv('tonCorecturi',pend);
function cor(a){return pend[a.l]||sent[a.l]}
function eff(a){var p=cor(a);return p&&p.t&&p.t!=='auto'?p.t:a.k}
function su(a){var p=cor(a);return p&&p.su?p.su:a.su}
function nd(a){var p=cor(a);return p&&p.nd?p.nd:[]}
function na(a){var p=cor(a);return p&&p.na?p.na:a.na}
function lim(z){if(!z)return '';var d=new Date(T.azi+'T12:00:00');d.setDate(d.getDate()-z);return d.toISOString().slice(0,10)}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function href(u){return /^https?:\/\//i.test(u||'')?esc(u):'#'}
function nv(v){return v?' <span class="niv n'+v+'" title="'+esc((T.nv&&T.nv[v])||v)+'">'+v+'</span>':''}
function dmy(d){return d.slice(8,10)+'.'+d.slice(5,7)+'.'+d.slice(0,4)}
var NVO={};[].forEach.call(document.querySelectorAll('[data-nv]'),function(b){NVO[b.dataset.nv]=1});
function nvAll(){for(var k in NVO)if(!NVO[k])return false;return true}
function nvOk(i){return nvAll()||A[i].u.some(function(u){return NVO[u[3]]})}
function inPer(){if(IP)return IP;var l=lim(z),seen={},out=[];for(var id in T.p){var p=T.p[id];if(p.x&&!cx.checked)continue;
 p.d.forEach(function(e){if(e[0]>=l&&!seen[e[2]]&&nvOk(e[2])){seen[e[2]]=1;out.push(e[2])}})}return IP=out}
// la Edit / alegerea etichetelor se redesenează doar listele cu știri, nu toate tabelele (mai rapid pe telefon)
function ref(){antrenat();detalii();bara()}
function bars(k,mx){return ['neg','neu','poz'].filter(function(t){return k[t]}).map(function(t){return '<i style="width:'+(100*k[t]/mx).toFixed(1)+'%;background:'+C[t]+'"></i>'}).join('')}
function nb(n,attrs,t){return n?'<button class="tr-nb '+t+'" '+attrs+' data-t="'+t+'" title="Vezi știrile">'+n+'</button>':'<span class="muted">0</span>'}
function run(){IP=null;var l=lim(z),rows=[],mx=1;
 for(var id in T.p){var p=T.p[id];if(p.x&&!cx.checked)continue;var k={neg:0,neu:0,poz:0};
  p.d.forEach(function(e){if(e[0]>=l&&nvOk(e[2]))k[eff(A[e[2]])]++});k.t=k.neg+k.neu+k.poz;if(!k.t)continue;k.id=id;k.n=p.n;k.x=p.x;rows.push(k);if(k.t>mx)mx=k.t}
 rows.sort(function(a,b){return b.neg-a.neg||b.t-a.t||a.n.localeCompare(b.n)});
 tb.innerHTML=rows.map(function(k,i){var ix=Math.round(100*(k.poz-k.neg)/k.t),at='data-pid="'+k.id+'"';
  var tip=esc(k.n)+': '+k.neg+' negative, '+k.neu+' neutre, '+k.poz+' pozitive';
  return '<tr'+(F&&F.pid===k.id?' class="sel"':'')+'><td class="n">'+(i+1)+'</td><td><a href="/persoane/'+k.id+'/">'+esc(k.n)+'</a>'+(k.x==2?' <span class="chip">organizație</span>':(k.x?' <span class="chip">conex</span>':''))+'</td>'+
  '<td><button class="tr-bar tr-barb" data-tip="'+tip+' · apasă ca să vezi știrile" '+at+' data-t="">'+bars(k,mx)+'</button></td><td class="n"><b>'+nb(k.neg,at,'neg')+'</b></td><td class="n">'+nb(k.neu,at,'neu')+'</td><td class="n">'+nb(k.poz,at,'poz')+'</td><td class="n">'+nb(k.t,at,'')+'</td>'+
  '<td class="n"><span class="tr-idx '+(ix<0?'neg':ix>0?'poz':'')+'">'+(ix>0?'+':'')+ix+'</span></td></tr>'}).join('')||'<tr><td colspan="8" class="muted">Nicio știre în perioada aleasă.</td></tr>';
 info.textContent=rows.length+' persoane cu știri '+(z?'în ultimele '+z+' zile':'în toată perioada monitorizată')+'. Ordonat după numărul de știri negative. Apasă pe un număr ca să vezi știrile.';
 surse();etich();antrenat();detalii();bara()}
function surse(){var S={},ix=inPer();ix.forEach(function(i){var a=A[i],t=eff(a),v={};a.u.forEach(function(u){if(v[u[0]]||!(nvAll()||NVO[u[3]]))return;v[u[0]]=1;
  var s=S[u[0]]||(S[u[0]]={n:u[0],r:u[2],v:u[3],neg:0,neu:0,poz:0,t:0});s[t]++;s.t++})});
 var L=Object.keys(S).map(function(k){return S[k]}).sort(function(a,b){return b.neg-a.neg||b.t-a.t||a.n.localeCompare(b.n)}),mx=1;
 L.forEach(function(s){if(s.t>mx)mx=s.t});var more=document.getElementById('trsm');more.hidden=srcAll||L.length<=15;
 document.getElementById('trs').innerHTML=(srcAll?L:L.slice(0,15)).map(function(s){var at='data-src="'+esc(s.n)+'"';
  return '<tr'+(F&&F.src===s.n&&!F.pid?' class="sel"':'')+'><td>'+esc(s.n)+(s.r?' <span class="chip tr-rus">presă de stat rusă</span>':'')+nv(s.v)+'</td><td><div class="tr-bar">'+bars(s,mx)+'</div></td>'+
  '<td class="n"><b>'+nb(s.neg,at,'neg')+'</b></td><td class="n">'+nb(s.neu,at,'neu')+'</td><td class="n">'+nb(s.poz,at,'poz')+'</td><td class="n">'+nb(s.t,at,'')+'</td></tr>'}).join('')||'<tr><td colspan="6" class="muted">Nicio știre în perioada aleasă.</td></tr>'}
function etich(){var N={},S={},ix=inPer();ix.forEach(function(i){var a=A[i],t=eff(a);
  na(a).forEach(function(e){N[e]=(N[e]||0)+1});su(a).forEach(function(e){var s=S[e]||(S[e]={neg:0,neu:0,poz:0});s[t]++})});
 document.getElementById('trn').innerHTML=Object.keys(N).sort(function(a,b){return N[b]-N[a]||a.localeCompare(b)}).map(function(e){
  return '<tr><td>'+esc(e)+'</td><td class="n">'+nb(N[e],'data-na="'+esc(e)+'"','')+'</td></tr>'}).join('')||'<tr><td colspan="2" class="muted">Niciun narativ în perioada aleasă.</td></tr>';
 document.getElementById('trsu').innerHTML=Object.keys(S).sort(function(a,b){return (S[b].neg+S[b].neu+S[b].poz)-(S[a].neg+S[a].neu+S[a].poz)||a.localeCompare(b)}).map(function(e){var at='data-su="'+esc(e)+'"';
  return '<tr><td>'+esc(e)+'</td><td class="n">'+nb(S[e].neg,at,'neg')+'</td><td class="n">'+nb(S[e].neu,at,'neu')+'</td><td class="n">'+nb(S[e].poz,at,'poz')+'</td></tr>'}).join('')||'<tr><td colspan="4" class="muted">Încă niciun subiect (le propune unitatea de analiză la următoarea monitorizare).</td></tr>'}
// limbaj estimativ pentru încredere (probabilitatea ca tonul ales să fie cel corect)
function est(c){return c>0.9?'aproape sigur':c>=0.75?'foarte probabil':c>=0.55?'probabil':c>=0.45?'șanse egale':c>=0.2?'puțin probabil':'foarte puțin probabil'}
function estP(c){return est(c)+' ('+Math.round(100*c)+'%)'}
function motiv(a){var p=cor(a);if(p&&p.t)return pend[a.l]?'✎ ton corectat de tine (netrimis)':'⏳ trimis spre învățare';
 if(a.s==='m')return '✔ ton corectat de tine';if(a.s==='a')return 'unitatea de analiză: '+estP(a.c);
 return 'automat, după cuvinte'+(a.w?' ('+a.w+')':' (niciun cuvânt-cheie găsit)')+': '+estP(a.c)}
// ciorna unei știri în modul „Edit”: tonul și etichetele, salvate abia la „Save”
function dr(i){var a=A[i];return ed[i]||(ed[i]={t:eff(a),su:su(a).slice(),na:na(a).slice(),nd:nd(a).slice()})}
function etRand(i,cuEdit){var a=A[i],e=ed[i],s=e?e.su:su(a),n=e?e.na:na(a),p=cor(a),src=p&&(p.su||p.na)?(pend[a.l]?'✎ netrimis':'⏳ trimis'):a.es==='m'?'✔ puse de tine':a.es==='a'?'propuse de unitatea de analiză':'';
 return '<div class="tr-et">'+s.map(function(x){return '<span class="tr-su">'+esc(x)+'</span>'}).join('')+n.map(function(x){return '<span class="tr-na">'+esc(x)+'</span>'}).join('')+
  (!s.length&&!n.length?'<span class="muted small">fără subiecte și narative</span>':'')+(src&&!e?' <span class="muted small">'+src+'</span>':'')+
  (cuEdit&&!e?'<button class="tr-ed" data-edit="'+i+'">✎ Edit</button>':'')+'</div>'+(e?editor(i):'')}
function editor(i){var e=dr(i);function grup(k,cur,cls,titlu){return '<div class="tr-eg"><b class="small">'+titlu+'</b><div>'+
  T.et[k].map(function(x){return '<button class="'+cls+(cur.indexOf(x)>=0?' on':'')+'" data-tg="'+i+'" data-k="'+k+'" data-e="'+esc(x)+'">'+esc(x)+'</button>'}).join('')+
  '</div><div class="tr-add"><input placeholder="Adaugă nou…" data-in="'+i+'" data-k="'+k+'" maxlength="80"><button data-add="'+i+'" data-k="'+k+'">+</button></div></div>'}
 return '<div class="tr-edp">'+grup('subiecte',e.su,'tr-su','Subiecte')+grup('narative',e.na,'tr-na','Narative promovate (judecate după răul adus societății, nu persoanei)')+
  '<details class="tr-eg tr-ndg"'+(e.nd.length?' open':'')+'><summary class="small"><b>Știrea e despre altcineva?</b> (doar pentru omonime, altă persoană cu același nume)</summary>'+
  '<p class="small muted">Apasă doar dacă știrea <b>nu</b> e despre persoana de mai jos: o scoate din dosarul ei și din Trend știri.</p><div>'+
  A[i].n.map(function(x){return '<button class="tr-nd'+(e.nd.indexOf(x)>=0?' on':'')+'" data-nd="'+i+'" data-e="'+esc(x)+'">'+(e.nd.indexOf(x)>=0?'✕ NU e despre ':'Nu e despre ')+esc(x)+'</button>'}).join('')+'</div></details></div>'}
function item(i){var a=A[i],t=eff(a),p=cor(a),e=ed[i];
 var pubs=a.u.map(function(u){return '<a href="'+href(u[1])+'" target="_blank" rel="noopener">'+esc(u[0])+'</a>'+(u[2]?' <span class="tr-rus">(presă de stat rusă)</span>':'')+nv(u[3])}).join(' · ');
 var tb=e?['neg','neu','poz'].map(function(v){return '<button data-i="'+i+'" data-dt="'+v+'" class="'+v+(e.t===v?' on':'')+'">'+ET[v]+'</button>'}).join('')+
   (a.s==='m'?'<button data-i="'+i+'" data-dt="auto" class="ux'+(e.t==='auto'?' on':'')+'" title="Renunță la corectarea ta: tonul revine automat">Automat</button>':'')+
   '<button class="tr-save" data-ok="'+i+'">Save</button><button class="ux" data-cancel="'+i+'">Renunță</button>'
  :'<span class="tr-ton '+t+'">'+ET[t]+'</span><button class="tr-ed" data-edit="'+i+'">✎ Edit</button>'+
   (pend[a.l]?'<button data-undo="'+i+'" class="ux" title="Anulează corectarea netrimisă">Anulează</button>':'');
 return '<li class="tr-it'+(e?' edit':'')+'"><div class="tr-top"><div><span class="tr-dot '+t+'"></span><span class="muted small">'+dmy(a.d)+'</span> '+
  '<a href="'+href(a.l)+'" target="_blank" rel="noopener"><b>'+esc(a.t)+'</b></a>'+(a.tg?' <span class="muted small">(Telegram, neverificat)</span>':'')+
  (a.o&&a.o!==a.t?'<div class="small muted">Original: '+esc(a.o)+'</div>':'')+
  '<div class="small muted">'+pubs+' · despre '+esc(a.n.join(', '))+' · <i>'+esc(motiv(a))+'</i></div>'+
  (nd(a).length&&!e?'<div class="small tr-err">✕ Marcată „nu e despre” '+esc(nd(a).join(', '))+': va fi scoasă din dosar.</div>':'')+'</div>'+
  '<div class="tr-tb" role="group" aria-label="Ton">'+tb+'</div></div>'+etRand(i,false)+'</li>'}
function potriveste(i){var a=A[i];
 if(F.pid&&!T.p[F.pid].d.some(function(e){return e[2]===i}))return false;
 if(F.src&&!a.u.some(function(u){return u[0]===F.src}))return false;
 if(F.na&&na(a).indexOf(F.na)<0)return false;if(F.su&&su(a).indexOf(F.su)<0)return false;return true}
function detalii(){if(!F){det.hidden=true;return}var ix=inPer().filter(potriveste);
 var k={neg:0,neu:0,poz:0};ix.forEach(function(i){k[eff(A[i])]++});
 var L=ix.filter(function(i){return !F.t||eff(A[i])===F.t}).sort(function(x,y){return A[y].d.localeCompare(A[x].d)});
 var S={};if(F.pid||F.na||F.su)L.forEach(function(i){var v={};A[i].u.forEach(function(u){if(!v[u[0]]){v[u[0]]=1;S[u[0]]=(S[u[0]]||0)+1}})});
 var titlu=[F.pid?esc(T.p[F.pid].n):'',F.na?'narativ: '+esc(F.na):'',F.su?'subiect: '+esc(F.su):'',F.src?'sursa '+esc(F.src):''].filter(Boolean).join(' · ');
 det.innerHTML='<div class="tr-dh"><b>'+titlu+'</b> <span class="muted small">· '+(z?'ultimele '+z+' zile':'toată perioada')+'</span><button class="tr-x" data-close aria-label="Închide">×</button></div>'+
  '<div class="tr-per">'+['','neg','neu','poz'].map(function(t){return '<button class="yr'+(F.t===t?' on':'')+'" data-ft="'+t+'">'+(t?(t==='neg'?'Negative':t==='neu'?'Neutre':'Pozitive')+' ('+k[t]+')':'Toate ('+(k.neg+k.neu+k.poz)+')')+'</button>'}).join('')+'</div>'+
  (Object.keys(S).length?'<div class="small tr-src">Surse'+(F.t?' ('+NM[F.t]+')':'')+': '+Object.keys(S).sort(function(a,b){return S[b]-S[a]||a.localeCompare(b)}).map(function(s){return '<button class="chip'+(F.src===s?' on':'')+'" data-fs="'+esc(s)+'">'+esc(s)+' · '+S[s]+'</button>'}).join('')+(F.src?' <button class="chip" data-fs="">toate sursele</button>':'')+'</div>':'')+
  '<ul class="tr-list">'+(L.slice(0,detN).map(item).join('')||'<li class="muted">Nicio știre.</li>')+'</ul>'+
  (L.length>detN?'<p class="small"><button class="yr" id="trdm">Arată mai multe ('+(L.length-detN)+')</button></p>':'');det.hidden=false}
function antrenat(){var ix=inPer().filter(function(i){var p=cor(A[i]);return A[i].s!=='m'&&!(p&&p.t)}).sort(function(x,y){return A[x].c-A[y].c||A[y].d.localeCompare(A[x].d)});
 document.getElementById('tram').hidden=ix.length<=antN;
 document.getElementById('tra').innerHTML=ix.slice(0,antN).map(function(i){var a=A[i],t=eff(a);
  return '<tr><td>'+esc(a.n.join(', '))+'</td><td class="n">'+dmy(a.d)+'</td><td class="tr-est"><b>'+est(a.c)+'</b><div class="small muted">'+Math.round(100*a.c)+'%</div></td><td><span class="tr-dot '+t+'"></span>'+ET[t]+
  '<div class="small muted">'+(a.s==='a'?'unitatea de analiză':'cuvinte-cheie')+'</div></td><td class="tr-fr"><a href="'+href(a.l)+'" target="_blank" rel="noopener">'+esc(a.t)+'</a>'+(a.o&&a.o!==a.t?'<div class="small muted">'+esc(a.o)+'</div>':'')+
  '<div class="small muted">'+esc(a.u[0][0])+(a.u[0][2]?' <span class="tr-rus">(presă de stat rusă)</span>':'')+nv(a.u[0][3])+(a.u.length>1?' și încă '+(a.u.length-1):'')+'</div></td>'+
  '<td><select data-sel="'+i+'" aria-label="Ton corect">'+['neg','neu','poz'].map(function(v){return '<option value="'+v+'"'+((ed[i]?ed[i].t:t)===v?' selected':'')+'>'+ET[v]+'</option>'}).join('')+'</select></td>'+
  '<td class="tr-etc">'+etRand(i,true)+'</td><td><button class="tr-save" data-save="'+i+'">Save</button></td></tr>'}).join('')||'<tr><td colspan="8" class="muted">Nimic de antrenat în perioada aleasă.</td></tr>'}
function bara(){var n=Object.keys(pend).length,m=Object.keys(sent).length;
 if((!n&&!m)||(!n&&barAscuns)){bar.hidden=true;return}bar.hidden=false;
 bar.innerHTML=n?'<span><b>'+n+'</b> '+(n===1?'știre corectată':'știri corectate')+' pe acest dispozitiv, netrimise.</span>'+
  '<button class="tr-save" data-send>Trimite spre învățare</button><button class="ux" data-drop>Renunță</button>'
  :'<span>⏳ '+m+' '+(m===1?'corectare trimisă':'corectări trimise')+' se învață; apar pe site în 3–6 minute (reîncarcă pagina).</span><button class="ux" data-hidebar title="Ascunde">×</button>';
 bar.classList.toggle('tr-bar-mic',!n)}
// trimiterea: direct din site, prin GitHub (cheia ta, păstrată doar în acest browser); fereastra se umple ca apa
var GH='https://api.github.com/repos/'+T.repo,mod=null,poll=null;
function cheie(){try{return localStorage.getItem('ghCheieTrend')||''}catch(e){return ''}}
function elem(l){var p=pend[l],o={link:l};if(p.t)o.ton=ETF[p.t];if(p.nd)o.nu_despre=p.nd;if(p.su)o.subiecte=p.su;if(p.na)o.narative=p.na;return o}
function fereastra(html){if(!mod){mod=document.createElement('div');mod.className='tr-mod';mod.setAttribute('role','dialog');mod.setAttribute('aria-modal','true');document.body.appendChild(mod)}
 mod.innerHTML='<div class="tr-box">'+html+'</div>';mod.hidden=false}
function inchide(){if(poll){clearTimeout(poll);poll=null}if(mod)mod.hidden=true}
function apa(p,titlu,text,gata){var y=(1-p)*160-320;
 fereastra('<div class="tr-water'+(gata?' gata':'')+'"><i class="w1" style="top:'+y+'px"></i><i class="w2" style="top:'+(y-6)+'px"></i><span>'+Math.round(100*p)+'%</span></div>'+
  '<h3>'+titlu+'</h3><p class="small">'+text+'</p>'+(gata?'<button class="tr-save" data-close-mod>'+(gata===2?'Închide':'Gata')+'</button>':''))}
function nivel(p){var w=mod&&mod.querySelector('.tr-water');if(!w)return;var y=(1-p)*160-320;w.querySelector('.w1').style.top=y+'px';w.querySelector('.w2').style.top=(y-6)+'px';w.querySelector('span').textContent=Math.round(100*p)+'%'}
function cereCheie(err){fereastra('<h3>Cheia GitHub (o singură dată)</h3>'+(err?'<p class="tr-err">'+esc(err)+'</p>':'')+
 '<p class="small">Ca să trimit corectările direct din site, fără pagina GitHub, am nevoie de o cheie care poate doar să deschidă „issues” în acest repo. Rămâne numai în acest browser.</p>'+
 '<ol class="small"><li>Deschide <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">GitHub → cheie nouă</a>.</li>'+
 '<li>Nume: <b>Trend știri</b>; Expiration: <b>366 days</b>.</li><li>Repository access: <b>Only select repositories</b> → <b>'+esc(T.repo.split('/')[1])+'</b>.</li>'+
 '<li>Permissions → Repository permissions → <b>Issues: Read and write</b>.</li><li><b>Generate token</b>, copiază cheia (începe cu github_pat_) și lipește-o aici:</li></ol>'+
 '<div class="tr-add"><input type="password" id="trck" placeholder="github_pat_…" autocomplete="off"><button class="tr-save" data-cheie>Salvează cheia</button></div>'+
 '<p class="small muted"><button class="ux" data-close-mod>Renunță</button></p>')}
function api(met,url,body){var k=cheie();return fetch(url,{method:met,headers:{'Authorization':'Bearer '+k,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'},body:body?JSON.stringify(body):undefined})
 .then(function(r){if(!r.ok)return r.text().then(function(t){var e=new Error(r.status===401?'Cheia nu mai e valabilă (expirată sau ștearsă).':r.status===403||r.status===404?'Cheia nu are dreptul „Issues: Read and write” pe acest repo.':'GitHub a răspuns '+r.status+'.');e.st=r.status;throw e});return r.json()})}
function trimite(){if(!cheie()){cereCheie();return}var L=Object.keys(pend),lista=L.map(elem),t0=Date.now();
 apa(0.08,'Trimit corectările…','Le trimit la GitHub ('+L.length+(L.length===1?' știre':' știri')+').');
 api('POST',GH+'/issues',{title:'Corectură ton ('+L.length+')',body:'Corectări trimise din pagina „Trend știri”.\n\n```json\n'+JSON.stringify(lista)+'\n```'})
 .then(function(iss){L.forEach(function(l){var p=pend[l];sent[l]={t:p.t,su:p.su,na:p.na,nd:p.nd,ts:Date.now(),iss:iss.number};delete pend[l]});sv('tonCorecturi',pend);sv('tonTrimise',sent);run();
  apa(0.3,'Învățăm din corectările tale…','Trimise. Acum unitatea de analiză recitește știrile cu exemplele tale (1–3 minute). Poți închide fereastra: continuă automat.');
  var n=0;(function verif(){n++;var p=Math.min(0.92,0.3+0.62*(1-Math.exp(-(Date.now()-t0)/70000)));nivel(p);
   api('GET',GH+'/issues/'+iss.number+'/comments').then(function(c){if(c&&c.length){var txt=c[c.length-1].body||'';
     apa(1,'Am învățat ✓',esc(txt.split('\n').filter(function(r){return /^(✅|🧠|🤖|🏷|⚠️)/.test(r)}).join(' ')).slice(0,600)+'<br>Site-ul se actualizează în aproximativ 3 minute; reîncarcă pagina apoi.',1);return}
    if(n<45)poll=setTimeout(verif,8000);else apa(p,'Încă lucrează…','Învățarea durează mai mult decât de obicei. Rezultatul apare oricum pe site; poți închide fereastra.',2)})
   .catch(function(){if(n<45)poll=setTimeout(verif,8000)})})()})
 .catch(function(e){if(e.st===401||e.st===403||e.st===404){cereCheie(e.message)}else apa(0.05,'Nu am putut trimite',esc(e.message||'Fără conexiune la GitHub.')+' Corectările au rămas salvate aici; încearcă din nou.',2)})}
function salv(){sv('tonCorecturi',pend);run()}
function save(i,t){var a=A[i],e=dr(i);if(t)e.t=t;pend[a.l]={t:e.t,su:e.su.slice(),na:e.na.slice(),ts:Date.now()};if(e.nd.length||nd(a).length)pend[a.l].nd=e.nd.slice();delete ed[i];salv()}
function toggle(i,k,x){var e=dr(i),cur=e[k==='subiecte'?'su':'na'],j=cur.indexOf(x);if(j>=0)cur.splice(j,1);else cur.push(x);ref()}
function adauga(i,k){var inp=document.querySelector('input[data-in="'+i+'"][data-k="'+k+'"]'),x=(inp&&inp.value||'').replace(/\s+/g,' ').trim().slice(0,80);if(!x)return;
 if(T.et[k].indexOf(x)<0){T.et[k].push(x);(noi[k]=noi[k]||[]).push(x);sv('tonEticheteNoi',noi)}
 var cur=dr(i)[k==='subiecte'?'su':'na'];if(cur.indexOf(x)<0)cur.push(x);ref()}
document.addEventListener('change',function(ev){var t=ev.target;if(t.dataset&&t.dataset.sel!=null&&ed[t.dataset.sel])ed[t.dataset.sel].t=t.value});
document.addEventListener('keydown',function(ev){if(ev.key==='Escape'&&mod&&!mod.hidden)inchide()});
document.addEventListener('keydown',function(ev){var t=ev.target;if(ev.key==='Enter'&&t.dataset&&t.dataset.in!=null){ev.preventDefault();adauga(+t.dataset.in,t.dataset.k)}});
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('button');if(!b)return;
 if(b.dataset.edit!=null){dr(+b.dataset.edit);ref();return}
 if(b.dataset.dt){dr(+b.dataset.i).t=b.dataset.dt;ref();return}
 if(b.dataset.ok!=null){save(+b.dataset.ok);return}
 if(b.dataset.cancel!=null){delete ed[b.dataset.cancel];ref();return}
 if(b.dataset.undo!=null){delete pend[A[+b.dataset.undo].l];salv();return}
 if(b.hasAttribute('data-close-mod')){inchide();return}
 if(b.hasAttribute('data-cheie')){var k=(document.getElementById('trck').value||'').trim();if(!/^(github_pat_|ghp_)\w{20,}$/.test(k)){cereCheie('Cheia nu arată ca o cheie GitHub (github_pat_…).');return}
  try{localStorage.setItem('ghCheieTrend',k)}catch(e){}api('GET',GH).then(function(){trimite()}).catch(function(e){try{localStorage.removeItem('ghCheieTrend')}catch(x){}cereCheie(e.message)});return}
 if(b.dataset.tg!=null){toggle(+b.dataset.tg,b.dataset.k,b.dataset.e);return}
 if(b.dataset.nd!=null){var e_=dr(+b.dataset.nd),j_=e_.nd.indexOf(b.dataset.e);if(j_>=0)e_.nd.splice(j_,1);else e_.nd.push(b.dataset.e);ref();return}
 if(b.dataset.add!=null){adauga(+b.dataset.add,b.dataset.k);return}
 if(b.dataset.save!=null){var s=document.querySelector('select[data-sel="'+b.dataset.save+'"]');save(+b.dataset.save,s.value);return}
 if(b.dataset.pid!=null||b.dataset.src!=null||b.dataset.na!=null||b.dataset.su!=null){F={pid:b.dataset.pid||'',src:b.dataset.src||'',na:b.dataset.na||'',su:b.dataset.su||'',t:b.dataset.t||''};detN=40;run();det.scrollIntoView({behavior:'smooth',block:'start'});return}
 if(b.dataset.ft!=null){F.t=b.dataset.ft;detalii();return}
 if(b.dataset.fs!=null){F.src=b.dataset.fs;detalii();return}
 if(b.hasAttribute('data-close')){F=null;run();return}
 if(b.hasAttribute('data-send')){trimite();return}
 if(b.hasAttribute('data-hidebar')){barAscuns=true;bara();return}
 if(b.id==='trdm'){detN+=40;detalii();return}
 if(b.hasAttribute('data-drop')){if(b.dataset.sure){pend={};sv('tonCorecturi',pend);run()}else{b.dataset.sure=1;b.textContent='Sigur? Apasă din nou'}return}
 if(b.id==='tram'){antN+=20;antrenat();return}
 if(b.id==='trsm'){srcAll=true;surse();return}});
[].forEach.call(document.querySelectorAll('[data-nv]'),function(b){b.onclick=function(){var k=b.dataset.nv,n=0;for(var x in NVO)n+=NVO[x];
 if(NVO[k]&&n===1)return;NVO[k]=NVO[k]?0:1;b.classList.toggle('on',!!NVO[k]);run()}});
[].forEach.call(document.querySelectorAll('[data-z]'),function(b){b.onclick=function(){z=+b.dataset.z;
 [].forEach.call(document.querySelectorAll('[data-z]'),function(o){o.classList.toggle('on',o===b)});run()}});
cx.onchange=run;run();})();
"""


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


def stiri_luna_rows():
    """Știrile (subiectele consolidate) pe persoană și lună: aceleași ca în Trend știri, cu ton și nivelul sursei."""
    rows = []
    for c in sorted(CATALOG, key=lambda c: c["n"]) + CONEXE + ORGS:
        for x in subiecte_p(c["id"]):
            d = (x.get("data") or "")[:10]
            if not re.match(r"\d{4}-\d\d-\d\d$", d) or not x.get("titlu") or ton.propriu(x, c["nume"]):
                continue
            link = x.get("link", "")
            pub = x.get("publicatie") or domain(link)
            alte = "; ".join("%s (%s)" % (y.get("publicatie") or domain(y.get("link", "")), y.get("link", "")) for y in (x.get("_alte") or [])[:6])
            rows.append({"luna": d[:7], "data": d, "id": str(c.get("n", c["id"])).zfill(2) if str(c.get("n", "")).isdigit() else str(c.get("n", c["id"])),
                         "pid": c["id"], "persoana": c["nume"], "titlu": x["titlu"], "titlu_original": x.get("titlu_original", ""),
                         "publicatie": pub + (" (presă de stat rusă)" if stat_rus(x.get("publicatie", ""), link) else ""),
                         "nivel": nivel(x.get("publicatie", ""), link), "ton": ton.ETICHETA[ton.ton(x)[0]], "telegram": bool(x.get("neverificat") or x.get("tip") == "telegram"),
                         "link": link, "alte": alte})
    rows.sort(key=lambda r: (r["data"], r["persoana"]), reverse=True)
    return rows


def build_stiri_persoana():
    """Secțiunea „Știri pe persoană” din Sumare lunare: alegi persoana și luna, vezi știrile ei și le exporți în Excel;
    plus fișierul complet registru/Stiri_pe_persoana.xlsx."""
    import excel
    rows = stiri_luna_rows()
    os.makedirs(os.path.join(OUT, "registru"), exist_ok=True)
    excel.build_stiri(os.path.join(OUT, "registru", "Stiri_pe_persoana.xlsx"), rows, TITLU)
    pers = [(r["pid"], r["persoana"]) for r in rows]
    pers = sorted(dict.fromkeys(pers), key=lambda t: t[1])
    luni = sorted({r["luna"] for r in rows}, reverse=True)
    data = [[r["luna"], r["data"], r["pid"], r["id"], r["persoana"], r["titlu"], r["titlu_original"], r["publicatie"], r["nivel"], r["ton"],
             1 if r["telegram"] else 0, r["link"], r["alte"]] for r in rows]
    opt_p = "".join('<option value="%s">%s</option>' % (E(i), E(n)) for i, n in pers)
    opt_l = "".join('<option value="%s">%s</option>' % (l, l) for l in luni)
    js = ("const D=%s;" % json.dumps(data, ensure_ascii=False).replace("</", "<\\/")) + """
const $=i=>document.getElementById(i), esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let cur=[];
function filt(){const p=$('sp-p').value,l=$('sp-l').value,t=$('sp-t').value,q=$('sp-q').value.toLowerCase();
 cur=D.filter(r=>(!p||r[2]===p)&&(!l||r[0]===l)&&(!t||r[9]===t)&&(!q||(r[5]+' '+r[6]+' '+r[7]).toLowerCase().includes(q)));
 $('sp-n').textContent=cur.length+' știri'+(p?'':' (toate persoanele)');
 $('sp-r').innerHTML=cur.slice(0,300).map(r=>'<li><span class="tr-dot '+({negativ:'neg',neutru:'neu',pozitiv:'poz'}[r[9]])+'" title="Ton: '+r[9]+'"></span>'
  +(r[11]?'<a href="'+esc(r[11])+'" rel="noopener" target="_blank">'+esc(r[5])+'</a>':esc(r[5]))
  +'<div class="meta">'+r[1].split('-').reverse().join('.')+' · '+esc(r[7])+(r[8]?' · '+esc(r[8]):'')+(p?'':' · '+esc(r[4]))+'</div></li>').join('')
  +(cur.length>300?'<li class="muted">… încă '+(cur.length-300)+'. Exportul în Excel le conține pe toate.</li>':'');}
function xl(){const H=['Luna','Data','Persoana','ID','Titlu','Titlu_original','Publicație','Nivel_sursă','Ton','Telegram','Link','Alte_publicații'];
 const c=v=>'<Cell><Data ss:Type="String">'+esc(v)+'</Data></Cell>';
 const row=a=>'<Row>'+a.map(c).join('')+'</Row>';
 const body=[row(H)].concat(cur.map(r=>row([r[0],r[1],r[4],r[3],r[5],r[6],r[7],r[8],r[9],r[10]?'da':'',r[11],r[12]]))).join('');
 const x='<?xml version="1.0" encoding="UTF-8"?><?mso-application progid="Excel.Sheet"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="Stiri"><Table>'+body+'</Table></Worksheet></Workbook>';
 const p=$('sp-p').selectedOptions[0].text.replace(/[^\\w]+/g,'_'),l=$('sp-l').value;
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([x],{type:'application/vnd.ms-excel'}));
 a.download='Stiri_'+($('sp-p').value?p:'toate')+'_'+(l||'toate-lunile')+'.xls';a.click();}
['sp-p','sp-l','sp-t'].forEach(i=>$(i).onchange=filt);$('sp-q').oninput=filt;$('sp-x').onclick=xl;filt();
"""
    return ('<h2 id="stiri-persoana">Știri pe persoană</h2><p class="muted">Alege persoana și luna: apar doar știrile ei din perioada aleasă '
            '(aceleași subiecte consolidate ca în „Trend știri”, cu tonul și nivelul sursei). Rezultatul se descarcă în Excel, curat, pentru analiză separată.</p>'
            '<div class="note"><label>Persoana <select id="sp-p"><option value="">Toate persoanele</option>%s</select></label> '
            '<label>Luna <select id="sp-l"><option value="">Toate lunile</option>%s</select></label> '
            '<label>Ton <select id="sp-t"><option value="">Orice</option><option>negativ</option><option>neutru</option><option>pozitiv</option></select></label> '
            '<input id="sp-q" type="search" placeholder="Caută în titlu / publicație"> '
            '<button id="sp-x" type="button">⬇ Descarcă Excel (selecția)</button> '
            '<a href="/registru/Stiri_pe_persoana.xlsx" download>⬇ Tot, pe persoane (foaie pe persoană)</a></div>'
            '<p class="small" id="sp-n"></p><ul class="news" id="sp-r"></ul><script>%s</script>' % (opt_p, opt_l, js))


def build_reports():
    rs = reports()
    items = "".join('<li><a href="/rapoarte/%s.html">%s</a></li>' % (r["slug"], E(r["titlu"])) for r in rs)
    write("rapoarte/index.html", page("Sumare lunare",
          '<h1>Sumare lunare</h1><p class="muted">Sumarele publicate de monitorizare (cu evaluarea RAV).</p>'
          + ('<ul class="news">%s</ul>' % items if items else '<p class="muted">Niciun sumar încă.</p>')
          + build_stiri_persoana()))
    for r in rs:
        write("rapoarte/%s.html" % r["slug"], page(r["titlu"],
              '<p class="small"><a href="/rapoarte/">← Toate sumarele</a></p><div class="prose">%s</div>' % md_to_html(r["text"])))


def build_registru():
    titles = {"raport": "Raport documentar", "acte": "Acte normative", "evenimente": "Evenimente comune", "distributie": "Distribuție"}
    surse = load(os.path.join(CONT, "surse.json"), []) or []
    names = {c["id"]: c["nume"] for c in CATALOG + CONEXE + ORGS}
    idx = {x["url"]: x for x in surse}
    for pid, p in sorted(PERS.items()):  # sursele aprobate din canalul de ciorne (date_lipsa.py le pune în data/persons)
        for u in p.get("sources") or []:
            if u.startswith("http") and pid in names:
                x = idx.setdefault(u, {"url": u, "fise": []})
                if x not in surse:
                    surse.append(x)
                if pid not in x["fise"]:
                    x["fise"].append(pid)
    for f in glob.glob(os.path.join(CONT, "pagini", "*.html")):
        name = os.path.basename(f)[:-5]
        with open(f, encoding="utf-8") as fh:
            doc = fh.read()
        bar = BAR % (E(TITLU), "".join('<a style="color:#cfe0f3!important" href="/registru/%s.html">%s</a>' % (k, v) for k, v in titles.items()))
        if re.search(r"<body\b", doc):
            doc = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + bar, doc, count=1)
        else:  # raportul nu are <body> explicit
            doc = doc.replace("<main", bar + "<main", 1)
        if name == "distributie":
            doc = sincron.distributie(doc, CATALOG)
        elif name == "raport":
            doc = sincron.raport(doc, CATALOG, BIO, len(surse), lambda i: "/fise/%s.html" % i, dt.date.today().strftime("%d.%m.%Y"))
        write("registru/%s.html" % name, tema(doc))
    rows = "".join('<li><a href="%s" rel="noopener" target="_blank">%s</a>%s <span class="muted small">%s</span></li>'
                   % (E(s["url"]), E(s["url"]), niv_html("", s["url"]), ", ".join('<a href="/fise/%s.html">%s</a>' % (d, E(names[d])) if d in names else E(str(d)) for d in s["fise"]))
                   for s in surse)
    extra = ' · <a href="/registru/registru_original.xlsx">descarcă registrul Excel original</a>' if os.path.exists(os.path.join(CONT, "registru_original.xlsx")) else ""
    # sursele oficiale verificate automat de monitorizare (din config.json), ex. gestionare-sanctiuni.gov.md
    cfg = load(os.path.join(ROOT, "config.json"), {}) or {}
    oficiale = [x for x in cfg.get("sources", []) if x.get("type") in ("page", "sanctions_list") and x.get("enabled", True)]
    orows = "".join('<li><a href="%s" rel="noopener" target="_blank">%s</a>%s</li>' % (E(x.get("record_url") or x["url"]), E(x.get("label") or x["url"]), niv_html("", x.get("record_url") or x["url"])) for x in oficiale)
    nivs = (_mon._niv_cfg()["cfg"].get("niveluri") or {}) if _mon else {}
    legenda = ('<h2>Nivelurile surselor</h2><p class="muted">Fiecare sursă are o insignă A1–A5 (pe site, în canalul Telegram și în Excel).</p>'
               + niv_legenda()) if nivs else ""
    write("registru/surse.html", page("Indexul surselor",
          '<h1>Indexul surselor</h1>' + legenda + '<h2>Surse oficiale verificate automat</h2><p class="muted">Monitorizarea le verifică de 4 ori pe zi și semnalează schimbările.</p>'
          '<ul class="plain">%s</ul><h2>Surse citate în fișe</h2><p class="muted">%d surse citate în fișe%s.</p><ul class="plain">%s</ul>' % (orows, len(surse), extra, rows)))


def adauga_conexe(date, conexiuni, persons, lista=None, tip="conex", tip_nume="Persoane conexe (nesancționate)", culoare="#0891b2", baza=1000):
    """Pune persoanele conexe (sau organizațiile monitorizate: tip „orgm”) în schemă ca tip separat, nu ca persoane sancționate.
    Legăturile lor sunt cele scrise de mână în conexe.json / organizatii.json; dacă fișele altor persoane le menționau deja ca
    entitate (ex. „Iurie Leancă” sau „Partidul „Șor”” în entitati.json), acele linii trec pe nodul nou."""
    lista = CONEXE if lista is None else lista
    date["tipuri"] = dict(date["tipuri"], **{tip: {"nume": tip_nume, "culoare": culoare}})
    # evenimentele datate din fișele lor (aceeași metodă ca la cei sancționați)
    extra = conexiuni.build(CATALOG + [dict(c, n=baza + i) for i, c in enumerate(lista)], persons, os.path.join(CONT, "fise"), PORTRETE)
    ids_noduri = {n["id"] for n in date["noduri"]}
    ent = load(os.path.join(SITE, "entitati.json"), {}) or {}
    alias = {}
    for c in lista:
        vechi = [e["id"] for e in ent.get("entitati", []) if norm(e["nume"]) == norm(c["nume"]) or e["id"] == c.get("entitate")]
        date["noduri"] = [n for n in date["noduri"] if n["id"] not in vechi]
        for l in date["legaturi"]:
            l["s"], l["t"] = (c["id"] if l["s"] in vechi else l["s"]), (c["id"] if l["t"] in vechi else l["t"])
        for e in date["evenimente"]:
            e["m"] = [c["id"] if m in vechi else m for m in e["m"]]
        p = PERS.get(c["id"], {})
        date["noduri"].append({"id": c["id"], "nume": c["nume"], "tip": tip, "nr": c["n"], "info": c["rezumat"],
                               "img": ("/portrete/" + c["portret"]) if PORTRETE and c.get("portret") else "",
                               "var": [v for v in p.get("variants", []) if v != c["nume"]][:6]})
        ids_noduri.add(c["id"])
        for v in vechi:
            alias[v] = c["id"]
    # legăturile după ce toate nodurile există: o organizație poate trimite la alta prin entitatea ei („sansa” → O06-…)
    for c in lista:
        pereche = {tuple(sorted((l["s"], l["t"]))): l for l in date["legaturi"]}
        for x in c.get("legaturi", []):
            x = dict(x, t=alias.get(x["t"], x["t"]))
            if x["t"] == c["id"]:
                continue
            if x["t"] not in ids_noduri:  # entitate nefolosită până acum în schemă (ex. o țară)
                nod = next((n for n in extra["noduri"] if n["id"] == x["t"]), None)
                if not nod:
                    continue
                date["noduri"].append(nod)
                ids_noduri.add(x["t"])
            nou = {"s": c["id"], "t": x["t"], "n": 1, "d": x.get("d", 0), "r": x["r"], "f": "relatie", "ev": [x.get("ev", "")]}
            vechea = pereche.get(tuple(sorted((c["id"], x["t"]))))
            if vechea:  # menționată deja în fișa celuilalt: păstrăm dovezile, rolul verificat are prioritate
                vechea.update({"r": x["r"], "d": max(vechea.get("d", 0), nou["d"]), "ev": nou["ev"] + (vechea.get("ev") or [])[:2]})
            else:
                date["legaturi"].append(nou)
        date["evenimente"] += [e for e in extra["evenimente"] if e.get("p") == c["id"] and all(m in ids_noduri for m in e["m"])]


def build_conexiuni():
    import sys
    sys.path.insert(0, SITE)
    import conexiuni
    import conexiuni_pagini as cp
    persons = {p["id"]: p for p in load(os.path.join(ROOT, "persons.json"), []) or []}
    for pid, p in PERS.items():  # variantele de nume din data/persons completează persons.json
        persons.setdefault(pid, {"id": pid, "name": p.get("name"), "variants": p.get("variants", [])})
    date = conexiuni.build(CATALOG, persons, os.path.join(CONT, "fise"), PORTRETE)
    if CONEXE:
        adauga_conexe(date, conexiuni, persons)
    if ORGS:  # organizațiile monitorizate înlocuiesc în schemă entitățile lor (ex. „partid-sor”), cu legăturile din fișe
        adauga_conexe(date, conexiuni, persons, ORGS, "orgm", "Organizații monitorizate", "#e11d48", 2000)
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


def build_despre():
    write("despre/index.html", page("Despre proiect", despre.body(len(CATALOG), len(CONEXE), len(ORGS)), "Ce este registrul OSINT-MD, cum funcționează și cum poate fi folosit"))


def build_conexe():
    """Meniul „Persoane conexe”: persoane NEsancționate, vizate indirect alături de cele sancționate."""
    names = {c["id"]: c["nume"] for c in CATALOG + CONEXE}  # o persoană conexă poate fi legată de alta (ex. A02 → A01)
    cards = []
    for i, c in enumerate(CONEXE, 1):
        n30 = count30(c["id"])
        legat = ", ".join(names.get(x, x) for x in c.get("legat_de", []))
        chips = '<span class="chip">%s</span>' % E(c["categorie"])
        if n30:
            chips += '<span class="chip">%d articole / 30 zile</span>' % n30
        cards.append(card_html(c, ("%s. %s" % (E(c["n"]), E(c["nume"])), E(c["rezumat"])), n30,
                               MENT[c["id"]][0]["data"] if MENT[c["id"]] else "",
                               chips + ('<p>Legat de: %s</p>' % E(legat) if legat else "")))
        build_person(i, c, conex=True)
        build_fisa(c)
    body = ('<h1>Persoane conexe</h1><p class="muted">Persoane care <b>nu sunt sancționate</b>, dar sunt vizate indirect alături de persoanele '
            'sancționate din registru: coinculpați, beneficiari sau decidenți în aceleași dosare, potrivit autorităților și presei.</p>'
            '<div class="note">Includerea aici nu înseamnă o sancțiune și nici o constatare proprie a registrului. Legătura este cea afirmată în '
            'sursele citate în fiecare fișă. Persoanele noi intră doar după aprobare (lista „aprobate” din monitorizare).</div>'
            '<div class="stats"><div class="stat"><b>%d</b>persoane conexe</div></div>'
            '<div class="grid">%s</div>' % (len(CONEXE), "".join(cards) or '<p class="muted">Nicio persoană încă.</p>'))
    write("conexe/index.html", page("Persoane conexe", body, "Persoane vizate indirect alături de persoanele sancționate"))


def build_organizatii():
    """Meniul „Organizații”: partide, instituții și asociații monitorizate pentru legăturile cu persoanele din registru
    (ex. Partidul „Șor”, Adunarea Populară a Găgăuziei). Fișă, profil și știri la fel ca la persoane."""
    names = {c["id"]: c["nume"] for c in CATALOG + CONEXE + ORGS}
    cards = []
    for i, c in enumerate(ORGS, 1):
        n30 = count30(c["id"])
        legat = ", ".join(names.get(x, x) for x in c.get("legat_de", []))
        chips = '<span class="chip">%s</span>' % E(c["categorie"])
        chips += "".join('<span class="chip">%s</span>' % E(x) for x in c.get("insigne", []))
        if c.get("regimuri"):
            chips += '<span class="chip">Sancțiuni %s</span>' % E(", ".join(c["regimuri"]))
        if n30:
            chips += '<span class="chip">%d articole / 30 zile</span>' % n30
        cards.append(card_html(c, ("%s. %s" % (E(c["n"]), E(c["nume"])), E(c["rezumat"])), n30,
                               MENT[c["id"]][0]["data"] if MENT[c["id"]] else "",
                               chips + ('<p>Legată de: %s</p>' % E(legat) if legat else "")))
        build_person(i, c, org=True)
        build_fisa(c)
    body = ('<h1>Organizații</h1><p class="muted">Partide, instituții și asociații <b>monitorizate</b> pentru legăturile lor cu persoanele din '
            'registru. Unele sunt ele însele sancționate (insigna „Sancțiuni”), altele nu (de exemplu, instituții publice ale autonomiei).</p>'
            '<div class="note">Includerea aici nu înseamnă o sancțiune și nici o constatare proprie a registrului. Legăturile sunt cele afirmate în '
            'sursele citate în fiecare fișă. Organizațiile noi intră doar după aprobarea ta; fiecare are o dată de revizuire.</div>'
            '<div class="stats"><div class="stat"><b>%d</b>organizații</div></div>'
            '<div class="flt"><input type="search" id="oq" placeholder="Caută organizația după nume…" aria-label="Caută organizația după nume" '
            'style="width:100%%;max-width:420px;padding:10px 14px;border:1px solid #c7d2fe;border-radius:12px;font:500 15px system-ui,sans-serif;margin:6px 0 4px">'
            '<span class="muted small" id="oqi" aria-live="polite" style="margin-left:10px"></span></div>'
            '<div class="grid" id="og">%s</div>'
            '<script>(function(){var q=document.getElementById("oq"),i=document.getElementById("oqi"),c=[].slice.call(document.querySelectorAll("#og>.card"));'
            'function n(s){return(s||"").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"")}'
            'var t=c.map(function(e){var h=e.querySelector("h3");return n(h?h.textContent:e.textContent)});'
            'q.oninput=function(){var v=n(q.value.trim()),k=0;c.forEach(function(e,j){var ok=!v||t[j].indexOf(v)>=0;e.style.display=ok?"":"none";if(ok)k++});'
            'i.textContent=v?k+" din "+c.length:""}})();</script>'
            % (len(ORGS), "".join(cards) or '<p class="muted">Nicio organizație încă.</p>'))
    write("organizatii/index.html", page("Organizații", body, "Organizații monitorizate pentru legăturile cu persoanele din registru"))


def fila():
    """Titlul și iconița din fila browserului, puse la fel pe toate paginile (inclusiv fișe și schemă)."""
    fav = os.path.join(SITE, "favicon.png")
    icon = ""
    if os.path.exists(fav):
        shutil.copyfile(fav, os.path.join(OUT, "favicon.png"))
        icon = '<link rel="icon" type="image/png" href="/favicon.png">'
    # manifest de aplicație: Chrome o instalează ca aplicație (fără bara de sus), nu ca simplă scurtătură
    manifest = {"name": "Monitor sancțiuni RM", "short_name": "Fidelis Patriae", "start_url": "/", "scope": "/", "id": "/",
                "display": "standalone", "display_override": ["window-controls-overlay", "standalone"],
                "background_color": "#0f172a", "theme_color": "#0f172a", "lang": "ro",
                "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                          {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                          {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}
    for n in (192, 512):
        shutil.copyfile(os.path.join(SITE, "icon-%d.png" % n), os.path.join(OUT, "icon-%d.png" % n))
    open(os.path.join(OUT, "manifest.webmanifest"), "w", encoding="utf-8").write(json.dumps(manifest, ensure_ascii=False))
    icon += ('<link rel="manifest" href="/manifest.webmanifest" crossorigin="use-credentials"><meta name="theme-color" content="#0f172a">'
             '<style>@media (display-mode:window-controls-overlay){body{padding-top:env(titlebar-area-height,0px)}}</style>')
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
                       lambda pid: conexiuni.fisa_text(os.path.join(CONT, "fise", pid + ".html")), DISCLAIMER, conexe=CONEXE + ORGS,
                       publicatie=lambda x: x.get("publicatie", "") + (" (presă de stat rusă)" if stat_rus(x.get("publicatie", ""), x.get("link", "")) else ""),
                       nivel=lambda x: nivel(x.get("publicatie", ""), x.get("link", "")), niveluri=_mon._niv_cfg()["cfg"].get("niveluri") if _mon else {})


def main():
    if not CATALOG:
        raise SystemExit("Lipsește site/continut/meta.json: rulați întâi site/extrage_registru.py")
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    sys.path.insert(0, SITE)
    import profil
    profil.NIV_TITLU = {k: "%s · %s: %s" % (k, v.get("nume", ""), v.get("descriere", "")) for k, v in ((_mon._niv_cfg()["cfg"].get("niveluri") or {}) if _mon else {}).items()}
    write("stil.css", CSS + profil.CSS + ton.CSS + NIV_CSS + sunet.CSS)
    shutil.copy(os.path.join(SITE, "fonturi.css"), os.path.join(OUT, "fonturi.css"))
    # Cloudflare: nimic nu se indexează, nimic nu se păstrează în cache-uri publice
    write("_headers", "/*\n  X-Robots-Tag: noindex, nofollow\n  Cache-Control: private, no-cache\n  Referrer-Policy: no-referrer\n")
    write("robots.txt", "User-agent: *\nDisallow: /\n")
    # redirecționări de la adresele vechi (după renumerotarea din 17.12.2026), ca marcajele și linkurile vechi să meargă
    _red = load(os.path.join(CONT, "redirectari_id.json"), {})
    write("_redirects", "".join("/persoane/%s/ /persoane/%s/ 301\n/fise/%s.html /fise/%s.html 301\n" % (o, n, o, n) for o, n in _red.items()))
    # căutarea „în textul fișelor” găsește și titlurile de presă din fișe (secțiunea „Evoluții recente din presă”)
    caut = load(os.path.join(CONT, "cautare.json"), {}) or {}
    for c in CATALOG + CONEXE + ORGS:
        tit = " ".join(e["t"] for e in evenimente_presa(c["id"]))
        if tit:
            caut[c["id"]] = (caut.get(c["id"], "") + " " + tit).strip()
    write("cautare.json", json.dumps(caut, ensure_ascii=False))
    if PORTRETE:
        shutil.copytree(os.path.join(CONT, "portrete"), os.path.join(OUT, "portrete"))
    xlsx = os.path.join(CONT, "registru_original.xlsx")
    if os.path.exists(xlsx):
        os.makedirs(os.path.join(OUT, "registru"), exist_ok=True)
        shutil.copy(xlsx, os.path.join(OUT, "registru", "registru_original.xlsx"))
    nl = build_conexiuni()
    conn_counts()
    build_index()
    for i, c in enumerate(sorted(CATALOG, key=lambda c: c["n"]), 1):
        build_person(i, c)
        build_fisa(c)
    build_conexe()
    build_despre()
    build_organizatii()
    build_news()
    build_trend()
    build_reports()
    build_registru()
    build_excel()
    fila()
    print("Conexiuni: %d legături găsite în fișe." % nl)
    n = sum(len(fs) for _, _, fs in os.walk(OUT))
    print("Site construit în public/: %d fișiere, portrete %s." % (n, "afișate" if PORTRETE else "ascunse"))
    try:  # 18.12.2026: greșelile de logică din cronologii doar se afișează aici (site-ul se publică oricum); PR-urile le blochează
        sys.path.insert(0, os.path.join(ROOT, "analiza"))
        import verifica_cronologii as _vc
        _pr = _vc.verifica(load(os.path.join(CONT, "biografii.json"), {}) or {}, _vc.nasteri(), load(os.path.join(ROOT, "analiza", "cronologii_exceptii.json"), {}) or {})
        print("Cronologii: " + ("nicio problemă găsită." if not _pr else "%d probleme de verificat:\n  - " % len(_pr) + "\n  - ".join(_pr)))
    except Exception as _e:  # noqa: BLE001
        print("Cronologii: verificarea n-a putut rula (%s)" % _e)


if __name__ == "__main__":
    main()
