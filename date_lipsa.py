#!/usr/bin/env python3
"""Căutarea zilnică a DATELOR LIPSĂ din fișe (15:00, ora Chișinăului, după căutarea de sancționați noi).
Cerut de utilizatoare la 09.12.2026: „un monitor care să caute mereu datele lipsă despre subiecți și să le completeze”.

Ce face:
  1. Face lista golurilor pentru fiecare subiect din registru (persoane 01…, persoane conexe A0x, organizații O0x):
     data și locul nașterii, cetățenia, portretul / sigla, biografia subțire, conturile publice, înregistrarea și data
     înființării firmelor, regimurile de sancțiuni care lipsesc de pe profil, linkurile moarte din raportul de linkuri.
  2. Caută completări în surse gratuite, de la cea mai sigură la cea mai puțin sigură:
       • lista consolidată OpenSanctions (aceeași descărcare ca noi_sanctionati.py) — date din listele OFICIALE;
       • Wikidata (+ Wikimedia Commons pentru portrete și sigle cu licență liberă);
       • Arhiva Internet (Wayback Machine) pentru linkurile moarte;
       • „deepsearch”: Claude cu căutare pe web, pentru 1 subiect pe zi (cel cu cele mai multe goluri, prin rotație),
         cu plafon lunar mic (config.json → date_lipsa → buget_lunar_usd). Se păstrează doar găsirile cu link la o
         pagină pe care căutarea a găsit-o efectiv; pagina e deschisă din nou ca să se verifice că valoarea apare în ea.
  3. Trimite câteva propuneri pe zi DOAR în canalul de ciorne, fiecare cu sursa și butoanele ✅ Aprob / ❌ Resping
     (același program Cloudflare ca celelalte butoane; numere p800001…). NIMIC nu se schimbă pe site fără „Aprob”.
     Portretele și siglele se văd în ciorne înainte de aprobare. Nu se propun niciodată adrese personale,
     telefoane sau e-mailuri. Găsirile care nu încap azi rămân la rând pentru zilele următoare.
  4. La „Aprob” (workflow „aprobare”): completarea intră în fișierele site-ului (data/persons, biografii.json,
     conexe.json, organizatii.json, conturi.json, portrete/), iar mesajul din ciorne primește decizia.
     La „Resping”: aceeași completare nu mai este propusă niciodată.

Rulare:
  python3 date_lipsa.py [--ftm fișier.ftm.json]   căutarea zilnică (workflow „noi-sanctionati”, după căutarea de sancționați)
  python3 date_lipsa.py --goluri                  doar lista golurilor (fără rețea)
  python3 date_lipsa.py --aplica p800001 a|r [cine]
  python3 date_lipsa.py --anunta p800001
Dependențe: biblioteca standard; Pillow doar pentru portrete (opțional).
"""
import argparse
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import monitor as M  # noqa: E402
import noi_sanctionati as NS  # noqa: E402

SITE = os.environ.get("NOI_SITE") or os.path.join(HERE, "site")
CONT = os.path.join(SITE, "continut")
ROOT = os.environ.get("NOI_ROOT") or HERE
STATE = os.path.join(ROOT, "state", "date_lipsa.json")
ADRESA = NS.ADRESA
TOKEN_START = 800000  # butoanele: „p800001”… (programul Cloudflare acceptă p + cifre; p9… = sancționați noi)

DEFAULTS = {
    "max_propuneri_zi": 6,        # câte completări pe zi în canalul de ciorne
    "subiecti_claude_zi": 1,      # câți subiecți pe zi trec prin căutarea pe web cu Claude
    "subiecti_wikidata_zi": 12,   # câți subiecți pe zi sunt căutați în Wikidata (prin rotație)
    "buget_lunar_usd": 3.0,       # plafonul lunar pentru Claude + căutare pe web; peste el: doar sursele gratuite
    "model": "claude-sonnet-5-5",
    "cautari_web_max": 6,         # câte căutări pe web are voie Claude pentru un subiect
}
PRET_CAUTARE = 0.01  # dolari pe o căutare pe web (10 $ / 1000)

CAMP = {  # câmp → (eticheta în mesaj, unde ajunge la aprobare)
    "data_nasterii": ("Data nașterii", "fișa de profil (Data nașterii)"),
    "loc_nasterii": ("Locul nașterii", "fișa de profil (Locul nașterii)"),
    "cetatenie": ("Cetățenie", "fișa de profil (Cetățenie)"),
    "portret": ("Portret", "portretul de pe site"),
    "sigla": ("Siglă", "sigla organizației de pe site"),
    "inregistrare": ("Înregistrare (IDNO, nr. registru)", "datele de identificare ale organizației"),
    "infiintare": ("Înființare", "datele de identificare ale organizației"),
    "eveniment": ("Biografie (eveniment nou)", "„Biografie cronologică și acuzații”"),
    "cont": ("Cont public (Telegram/rețele)", "„Conturi” pe profil"),
    "regim": ("Regim de sancțiuni lipsă", "insigna de pe profil + un eveniment în biografie"),
    "link_mort": ("Link mort → copie arhivată", "toate fișierele în care apare linkul"),
}
PRIORITATE = {"OpenSanctions": 0, "Wayback": 1, "Wikidata": 2, "Claude + web": 3}

# adrese personale, telefoane, e-mailuri: nu se propun niciodată
PRIVAT = re.compile(r"\b(str\.|strada|bd\.|bulevardul|ap\.|apartament|şos\.|șos\.|ул\.|улица|кв\.|дом\s*\d|"
                    r"tel\.?|telefon|phone|\+373|@[a-z0-9-]+\.[a-z]{2,}|mun\.\s*\w+,\s*str)", re.I)
SOCIAL = re.compile(r"facebook\.com|youtube\.com|instagram\.com|tiktok\.com|t\.me/|x\.com/|twitter\.com|vk\.com|ok\.ru", re.I)
CONDAMN = re.compile(r"condamn|осужд|convicted|sentenced", re.I)

ISO_TARA = {"md": "Republica Moldova", "ro": "România", "ru": "Federația Rusă", "ua": "Ucraina", "il": "Israel",
            "by": "Belarus", "bg": "Bulgaria", "tr": "Turcia", "cy": "Cipru", "ae": "Emiratele Arabe Unite",
            "us": "SUA", "de": "Germania", "kz": "Kazahstan", "gr": "Grecia", "ee": "Estonia", "lv": "Letonia",
            "lt": "Lituania", "pl": "Polonia", "it": "Italia", "fr": "Franța", "es": "Spania", "gb": "Marea Britanie",
            "ge": "Georgia", "am": "Armenia", "az": "Azerbaidjan", "uz": "Uzbekistan", "kg": "Kârgâzstan",
            "ch": "Elveția", "at": "Austria", "cz": "Cehia", "hu": "Ungaria", "rs": "Serbia", "me": "Muntenegru"}
REGIM_SCURT = {"SUA (OFAC)": "SUA", "SUA": "SUA", "Uniunea Europeană": "UE", "Regatul Unit": "Regatul Unit",
               "Canada": "Canada", "Elveția (SECO)": "Elveția", "Republica Moldova": "R. Moldova"}
# listele naționale care preiau (și) lista UE: nu sunt regim separat când profilul are deja „UE”
COPII_UE = {"Franța", "Monaco", "Belgia"}
LOC_FIX = [(r"\s*[,:]?\s*\(?(?:former USSR|ex-URSS)\)?", ""), (r"\(now Republic of Moldova\)|\(нині Молдова\)", ""),
           (r"MOLDOVA, REPUBLIC OF|Republic of Moldova|RSS de Moldavie|SSR Moldova|MOLDAVIE|Молдавська РСР|\bMoldova\b",
            "Republica Moldova"), (r"\bUkraine\b|UKRAINE", "Ucraina"), (r"\bChisinau\b", "Chișinău"), (r"\bBalti\b", "Bălți"),
           (r"\bOdessa\b", "Odesa"), (r"\bCalarasi\b", "Călărași"), (r"^Village de ", ""), (r", comté de ", ", raionul "),
           (r"\s*:\s*", ", "), (r"(Republica Moldova)(,\s*Republica Moldova)+", r"\1"), (r"\s{2,}", " ")]


def loc_ro(v):
    """Locul nașterii din liste (engleză/franceză/ucraineană) în forma românească obișnuită."""
    for a, b in LOC_FIX:
        v = re.sub(a, b, v)
    v = v.strip(" ,")
    return re.sub(r"Republica Republica Moldova", "Republica Moldova", v)


NOD_REGIM = {"ue": "UE", "sua": "SUA", "uk": "Regatul Unit", "canada": "Canada", "elvetia": "Elveția",
             "md-national": "R. Moldova"}

load, save, E = NS.load, NS.save, NS.E


def today():
    return M.local().date()


def fmt(v):
    """„1979-07-13” → „13.07.1979”; „1979” rămâne „1979”."""
    v = (v or "").strip()
    m = re.match(r"^\+?(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    m = re.match(r"^\+?(\d{4})-(\d{2})$", v)
    if m:
        return f"{m.group(2)}.{m.group(1)}"
    return v


def key_of(pid, camp, val):
    return hashlib.sha256(f"{pid}|{camp}|{M.norm(str(val))[:200]}".encode()).hexdigest()[:14]


# ───────────────────────── subiecții și golurile lor ─────────────────────────

def subjects():
    """Toți subiecții registrului, cu datele de care e nevoie pentru goluri."""
    pers_cfg = {p["id"]: p for p in load(os.path.join(ROOT, "persons.json"), []) or []}
    auto = load(os.path.join(ROOT, "data", "persoane_auto.json"), {}) or {}
    for p in auto.get("persoane", []):
        if p.get("id"):
            pers_cfg.setdefault(p["id"], p)
    bios = load(os.path.join(CONT, "biografii.json"), {}) or {}
    conturi = load(os.path.join(CONT, "conturi.json"), {}) or {}
    out = []
    for tip, fn in (("persoana", "meta.json"), ("conex", "conexe.json"), ("organizatie", "organizatii.json")):
        for c in load(os.path.join(CONT, fn), []) or []:
            pid = c["id"]
            p = load(os.path.join(ROOT, "data", "persons", pid + ".json"), {}) or {}
            pc = pers_cfg.get(pid, {})
            bio = c["biografie"] if "biografie" in c else bios.get(pid, [])
            portret = c.get("portret") and os.path.exists(os.path.join(CONT, "portrete", c["portret"]))
            out.append({"id": pid, "n": c.get("n"), "nume": c.get("nume") or pid, "tip": tip, "fisier": fn,
                        "variante": [v for v in [c.get("nume")] + list(pc.get("variants") or p.get("variants") or []) if v],
                        "p": p, "c": c, "bio": bio or [], "portret": bool(portret),
                        "conturi": (conturi.get(pid) or {}).get("conturi") or []})
    return out


def gaps(s):
    """Câmpurile care lipsesc pentru un subiect."""
    g = []
    if s["tip"] == "organizatie":
        labels = " | ".join(l for l, _ in s["c"].get("date_identificare") or [])
        if not (s["c"].get("logo") and s["portret"]):
            g.append("sigla")
        if not re.search(r"Înregistrare|IDNO|Nr\. de înregistrare", labels):
            g.append("inregistrare")
        if "Înființare" not in labels and not re.search(r"\d{2}\.\d{2}\.\d{4}", json.dumps(s["c"].get("date_identificare") or [], ensure_ascii=False)):
            g.append("infiintare")
    else:
        if not s["p"].get("birth_date"):
            g.append("data_nasterii")
        if not s["p"].get("birth_place"):
            g.append("loc_nasterii")
        if not s["p"].get("citizenship"):
            g.append("cetatenie")
        if not s["portret"]:
            g.append("portret")
        if not s["conturi"]:
            g.append("cont")
    if len(s["bio"]) < 4:
        g.append("eveniment")
    return g


def known_regimes(s, fisa_rx):
    """Regimurile pe care profilul le arată deja (aceleași reguli ca site-ul: textul fișei + listele citite de monitor)."""
    out = set(s["p"].get("regimuri_extra") or []) | set(s["c"].get("regimuri") or [])
    fp = os.path.join(CONT, "fise", s["id"] + ".html")
    txt = open(fp, encoding="utf-8").read() if os.path.exists(fp) else ""
    txt += " " + " ".join(b.get("text", "") for b in s["bio"])
    for nid, rx in fisa_rx:
        if rx.search(txt):
            out.add(NOD_REGIM.get(nid, nid))
    st = load(os.path.join(ROOT, "state", "state.json"), {}) or {}
    names = {M.norm(v) for v in s["variante"]}
    for k, lab in (("list:eu", "UE"), ("list:ofac", "SUA"), ("list:uk", "Regatul Unit"), ("list:canada", "Canada")):
        for e in (st.get(k) or {}).values():
            if any(M.norm(n) in names for n in e.get("names", [])):
                out.add(lab)
    return out


def regime_patterns():
    ent = load(os.path.join(SITE, "entitati.json"), {}) or {}
    xs = ent.get("entitati", []) if isinstance(ent, dict) else ent
    out = []
    for e in xs:
        if isinstance(e, dict) and e.get("tip") == "sanctiuni" and e.get("model"):
            try:
                out.append((e["id"], re.compile(e["model"])))
            except re.error:
                pass
    return out


def dead_links():
    """Linkurile moarte din ultimul raport (verifica_linkuri.py) care încă apar în fișiere: url → [id-uri]."""
    rap = os.path.join(ROOT, "data", "rapoarte", "linkuri.md")
    if not os.path.exists(rap):
        return {}
    txt = open(rap, encoding="utf-8").read()
    sec = txt.split("## Moarte", 1)[1].split("\n## ", 1)[0] if "## Moarte" in txt else ""
    out = {}
    for m in re.finditer(r"^- (\S+) \(\d+\)\s*·\s*în:\s*(.+)$", sec, re.M):
        url = html.unescape(m.group(1))
        ids = sorted(set(re.findall(r"\b(?:\d{2}|A\d{2}|O\d{2})-[a-z0-9-]+", m.group(2))))
        if ids and files_with(url):
            out[url] = ids
    return out


def data_files():
    for d, _, fs in os.walk(CONT):
        for f in fs:
            if f.endswith((".json", ".html")) and "ton_" not in f and f != "cautare.json":
                yield os.path.join(d, f)
    pdir = os.path.join(ROOT, "data", "persons")
    if os.path.isdir(pdir):
        for f in os.listdir(pdir):
            yield os.path.join(pdir, f)


def files_with(url):
    alts = {url, url.replace("&", "&amp;"), json.dumps(url)[1:-1]}
    return [f for f in data_files() if any(a in open(f, encoding="utf-8", errors="replace").read() for a in alts)]


# ───────────────────────── surse ─────────────────────────

def find_opensanctions(path, subs, pats):
    """Din fișierul FollowTheMoney: datele oficiale ale subiecților deja în registru."""
    known = NS.known_registry()
    by_id = {s["id"]: s for s in subs}
    ents, sanc = {}, {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if '"Sanction"' not in line and '"md"' not in line:
                continue  # grăbește citirea: doar sancțiunile și entitățile legate de RM
            try:
                e = json.loads(line)
            except ValueError:
                continue
            sch = e.get("schema")
            if sch == "Sanction":
                for t in NS.props(e, "entity"):
                    sanc.setdefault(t, []).append(e)
                continue
            if sch not in NS.FTM_PERS | NS.FTM_ORG:
                continue
            k = NS.find_known(NS.props(e, "name") + NS.props(e, "alias") + [e.get("caption", "")], known, 0.93)
            if k and k[0] in by_id:
                ents.setdefault(k[0], []).append(e)
    out = []
    for pid, es in ents.items():
        s = by_id[pid]
        g = gaps(s)
        for e in es:
            src = f"https://www.opensanctions.org/entities/{e['id']}/"
            base = {"id": pid, "sursa_tip": "OpenSanctions", "url": src, "titlu_sursa": "OpenSanctions (liste oficiale)",
                    "verificat": True}
            if "data_nasterii" in g and NS.props(e, "birthDate"):
                out.append(dict(base, camp="data_nasterii", valoare=" sau ".join(fmt(x) for x in sorted(set(NS.props(e, "birthDate")))[:2])))
            if "loc_nasterii" in g and NS.props(e, "birthPlace"):
                v = loc_ro(max(NS.props(e, "birthPlace"), key=lambda x: (bool(re.search("[ăâîșț]", x)), len(x))))
                if not PRIVAT.search(v):
                    out.append(dict(base, camp="loc_nasterii", valoare=v))
            ct = [ISO_TARA.get(x.lower(), x.upper()) for x in NS.props(e, "citizenship") + NS.props(e, "nationality")]
            if "cetatenie" in g and ct:
                out.append(dict(base, camp="cetatenie", valoare=", ".join(dict.fromkeys(ct))))
            if "inregistrare" in g:
                nr = NS.props(e, "registrationNumber") + NS.props(e, "idNumber") + NS.props(e, "innCode")
                if nr:
                    out.append(dict(base, camp="inregistrare", valoare=", ".join(dict.fromkeys(nr[:3]))))
            if "infiintare" in g and NS.props(e, "incorporationDate"):
                out.append(dict(base, camp="infiintare", valoare=fmt(NS.props(e, "incorporationDate")[0])))
            if s["tip"] == "conex":
                continue  # persoanele conexe nu primesc insigne de sancțiuni
            have = known_regimes(s, pats)
            noi = []
            for sx in sanc.get(e["id"], []):
                for ds in sx.get("datasets") or e.get("datasets") or []:
                    if ds in NS.DEFAULTS["seturi_excluse"]:
                        continue
                    lab, lurl = NS.juris_of(ds)
                    if lab == ds:
                        continue  # set necunoscut (de ex. liste de persoane expuse politic): nu e regim de sancțiuni
                    short = REGIM_SCURT.get(lab, lab)
                    if short in have or (short in COPII_UE and "UE" in have):
                        continue
                    when = min([NS.iso(x) for x in NS.props(sx, "startDate") + NS.props(sx, "listingDate") if NS.iso(x)] or [""])
                    prog = NS.p1(sx, "program")
                    noi.append((short, lab, when, prog if prog and len(prog) < 80 else "", NS.p1(sx, "sourceUrl") or lurl or src))
                    have.add(short)
            if noi:  # o singură propunere pe subiect, cu toate regimurile lipsă
                noi.sort(key=lambda x: x[2] or "9999")
                out.append(dict(base, camp="regim", valoare=", ".join(x[0] for x in noi), data=fmt(noi[0][2]), url=noi[0][4],
                                titlu_sursa=f"{noi[0][1]} — lista oficială", sursa2=src, regimuri=[x[0] for x in noi],
                                surse_extra=[{"titlu": f"{x[1]} — lista oficială", "url": x[4]} for x in noi[1:]],
                                text="Desemnare pe listele de sancțiuni: " + "; ".join(
                                    x[1] + (f" ({x[3]})" if x[3] else "") + (f", {fmt(x[2])}" if x[2] else "") for x in noi)
                                + ". Motivările aparțin autorităților care au sancționat."))
    return out


UA_WIKI = "osint-registry-gaps/1.0 (GitHub Actions; daily, low volume) python-urllib"
WIKI_STOP = [False]  # 10.12.2026: Wikidata a dat 429 pe IP-urile GitHub; după primul refuz ne oprim până a doua zi


def _json(url, timeout=30):
    wiki = "wikidata.org" in url
    if wiki and WIKI_STOP[0]:
        raise RuntimeError("Wikidata: pauză după 429")
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA_WIKI if wiki else M.UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < 2:
                time.sleep(min(int(e.headers.get("Retry-After") or 10), 30))
                continue
            if e.code == 429 and wiki:
                WIKI_STOP[0] = True
            raise


def wikidata(s):
    """Wikidata: elementul subiectului (doar dacă numele se potrivește exact și e legat de Moldova)."""
    want = {NS.name_key(v) for v in s["variante"]} - {""}
    qid = None
    for lang, q in (("ro", s["nume"]), ("en", s["nume"]), ("ru", next((v for v in s["variante"] if re.search("[а-я]", v.lower())), ""))):
        if not q:
            continue
        r = _json("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "wbsearchentities", "search": q, "language": lang, "uselang": lang, "type": "item", "limit": 5, "format": "json"}))
        for hit in r.get("search", []):
            lbls = [hit.get("label", "")] + list((hit.get("match") or {}).get("text", "").split("|"))
            if any(NS.name_key(x) in want for x in lbls if x):
                qid = hit["id"]
                break
        if qid:
            break
    if not qid:
        return []
    ent = _json(f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json")["entities"][qid]
    cl = ent.get("claims", {})

    def vals(p):
        return [((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") for c in cl.get(p, [])
                if ((c.get("mainsnak") or {}).get("datavalue"))]
    ids = lambda p: [v.get("id") for v in vals(p) if isinstance(v, dict) and v.get("id")]  # noqa: E731
    desc = " ".join(d.get("value", "") for d in (ent.get("descriptions") or {}).values())
    moldova = "Q217" in ids("P27") + ids("P17") + ids("P495") or re.search(r"moldov|молдав|молдов", desc, re.I)
    if not moldova:
        return []
    org = s["tip"] == "organizatie"
    if org == ("Q5" in ids("P31")):
        return []  # om ↔ organizație: alt element cu același nume

    def labels(qs):
        if not qs:
            return []
        r = _json("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "wbgetentities", "ids": "|".join(qs[:6]), "props": "labels", "languages": "ro|en", "format": "json"}))
        return [(e.get("labels", {}).get("ro") or e.get("labels", {}).get("en") or {}).get("value", q)
                for q, e in r.get("entities", {}).items()]
    src = f"https://www.wikidata.org/wiki/{qid}"
    base = {"id": s["id"], "sursa_tip": "Wikidata", "url": src, "titlu_sursa": f"Wikidata {qid} (bază colaborativă)", "verificat": True}
    g, out = gaps(s), []

    def tm(p):
        for v in vals(p):
            if isinstance(v, dict) and v.get("time"):
                t, prec = v["time"], v.get("precision", 11)
                return fmt(t[1:11] if prec >= 11 else (t[1:8] if prec == 10 else t[1:5]))
        return ""
    if "data_nasterii" in g and tm("P569"):
        out.append(dict(base, camp="data_nasterii", valoare=tm("P569")))
    if "loc_nasterii" in g and ids("P19"):
        out.append(dict(base, camp="loc_nasterii", valoare=", ".join(labels(ids("P19")))))
    if "cetatenie" in g and ids("P27"):
        out.append(dict(base, camp="cetatenie", valoare=", ".join(labels(ids("P27")))))
    if "infiintare" in g and tm("P571"):
        out.append(dict(base, camp="infiintare", valoare=tm("P571")))
    img = [v for v in vals("P154" if org else "P18") if isinstance(v, str)]
    if img and ("sigla" if org else "portret") in g:
        fn = img[0].replace(" ", "_")
        out.append(dict(base, camp="sigla" if org else "portret", valoare=fn,
                        imagine="https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(fn) + "?width=800",
                        url="https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(fn),
                        titlu_sursa="Wikimedia Commons (licență liberă; vezi pagina fișierului)"))
    if "cont" in g:
        for p, plat, tpl in (("P3789", "Telegram", "https://t.me/{}"), ("P2013", "Facebook", "https://www.facebook.com/{}"),
                             ("P2003", "Instagram", "https://www.instagram.com/{}"), ("P2002", "X (Twitter)", "https://x.com/{}"),
                             ("P2397", "YouTube", "https://www.youtube.com/channel/{}")):
            for v in vals(p)[:1]:
                if isinstance(v, str):
                    out.append(dict(base, camp="cont", valoare=tpl.format(v), cont={"platforma": plat, "nume": v}))
    return out


def wayback(url):
    try:
        r = _json("https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe=""), timeout=30)
    except Exception:  # noqa: BLE001
        return ""
    c = (r.get("archived_snapshots") or {}).get("closest") or {}
    return c.get("url", "").replace("http://web.archive.org", "https://web.archive.org") if c.get("available") else ""


# ───────────────────────── „deepsearch”: Claude cu căutare pe web ─────────────────────────

DEEP_SYSTEM = """Ești analist OSINT și completezi, în limba română, golurile din fișa unui subiect dintr-un registru privat al persoanelor și organizațiilor sancționate legate de Republica Moldova.
Cauți pe web DOAR câmpurile cerute și întorci doar ce găsești în surse de încredere (acte oficiale, registre publice, presă cunoscută, Wikipedia cu sursă).
Reguli stricte:
- Fiecare găsire are linkul exact al paginii în care ai citit-o (o pagină întoarsă de căutare) și un citat scurt copiat din ea.
- Fără presupuneri și fără fapte care nu sunt scrise în sursă. Dacă nu ești sigur că pagina e despre ACEEAȘI persoană/organizație (omonime!), nu o folosești.
- Unde nu există condamnare definitivă scrii „este acuzat(ă)” / „potrivit procurorilor”; motivările sancțiunilor aparțin autorităților („potrivit …”).
- Nu întorci NICIODATĂ adrese de domiciliu, telefoane, e-mailuri, date despre copii sau rude minore, date medicale.
- Nu scrii despre căi de atac sau caracterul definitiv al hotărârilor de dizolvare a partidelor.
- Evenimentele de biografie: dată (zz.ll.aaaa sau aaaa), o propoziție scurtă neutră, ce nu e deja în lista „deja știm”.
- Conturile: doar conturi publice proprii (Telegram, Facebook, Instagram, X, YouTube, TikTok, site oficial), cu dovada că sunt ale subiectului.
La final răspunzi DOAR cu un obiect JSON, fără alt text:
{"gasiri":[{"camp":"data_nasterii|loc_nasterii|cetatenie|inregistrare|infiintare|eveniment|cont","valoare":"…","data":"…","text":"…","platforma":"…","url":"…","titlu_sursa":"…","citat":"…"}]}
Pentru „eveniment”: „data” + „text”; pentru „cont”: „valoare” = adresa contului + „platforma”; pentru restul: „valoare”. Listă goală dacă nu găsești nimic sigur."""


def claude_deep(s, cfg, st):
    """Un subiect prin Claude + căutare pe web. Întoarce găsirile (nevalidate încă) și URL-urile văzute de căutare."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    spent = float(st.setdefault("cost", {}).get(month, 0.0))
    if not key or spent >= float(cfg["buget_lunar_usd"]):
        return [], set()
    g = [x for x in gaps(s) if x not in ("portret", "sigla")]  # imaginile: doar din Wikimedia Commons, nu de pe web
    if not g:
        return [], set()
    deja = [f"{b.get('data', '')}: {b.get('text', '')[:160]}" for b in s["bio"][-12:]]
    info = {"nume": s["nume"], "alte_forme": s["variante"][:6], "tip": {"persoana": "persoană sancționată", "conex": "persoană conexă (nesancționată)",
                                                                         "organizatie": "organizație"}[s["tip"]],
            "rezumat": s["c"].get("rezumat", ""), "categorie": s["c"].get("categorie", ""),
            "deja_stim": {"data_nasterii": s["p"].get("birth_date") or "", "cetatenie": s["p"].get("citizenship") or "",
                          "biografie": deja, "conturi": [c.get("url") for c in s["conturi"]]},
            "campuri_cautate": {x: CAMP[x][0] for x in g}}
    msgs = [{"role": "user", "content": "Completează golurile pentru:\n" + json.dumps(info, ensure_ascii=False, indent=1)}]
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": int(cfg["cautari_web_max"])}]
    urls, text, cost = set(), "", 0.0
    for _ in range(4):  # pause_turn: continuăm de unde a rămas
        body = {"model": cfg["model"], "max_tokens": 12000, "system": DEEP_SYSTEM, "messages": msgs, "tools": tools,
                "output_config": {"effort": "medium"}}
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                out = json.load(r)
        except Exception as e:  # noqa: BLE001
            print(f"Claude (căutare pe web): {e}", file=sys.stderr)
            break
        u = out.get("usage") or {}
        cost += M.claude_cost(cfg["model"], u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
                              + u.get("cache_read_input_tokens", 0) // 10, u.get("output_tokens", 0))
        cost += PRET_CAUTARE * int(((u.get("server_tool_use") or {}).get("web_search_requests")) or 0)
        for b in out.get("content", []):
            if b.get("type") == "web_search_tool_result" and isinstance(b.get("content"), list):
                urls |= {x.get("url") for x in b["content"] if x.get("url")}
            for c in b.get("citations") or []:
                if c.get("url"):
                    urls.add(c["url"])
        text = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text") or text
        if out.get("stop_reason") != "pause_turn":
            break
        msgs = msgs[:1] + [{"role": "assistant", "content": out["content"]}]
    st["cost"][month] = round(spent + cost, 4)
    try:
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        return [], urls
    return [x for x in data.get("gasiri") or [] if isinstance(x, dict)], urls


def page_text(url):
    try:
        raw = M.fetch(url, timeout=25, retries=1)
    except Exception:  # noqa: BLE001
        return None
    t = raw.decode("utf-8", errors="replace")
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", t)
    return M.norm(html.unescape(re.sub(r"<[^>]+>", " ", t)))


def validate_deep(s, found, urls):
    """Doar găsirile cu link văzut de căutare, fără date private; verifică pagina (citatul sau valoarea apare în ea)."""
    out, g = [], gaps(s)
    for x in found:
        camp, url = x.get("camp"), (x.get("url") or "").strip()
        if camp not in g or not url.startswith("http") or url not in urls:
            continue
        val = (x.get("valoare") or "").strip()
        txt = (x.get("text") or "").strip()
        if camp == "eveniment" and not (txt and x.get("data")):
            continue
        if camp != "eveniment" and not val:
            continue
        if PRIVAT.search(val + " " + txt):
            continue
        if camp == "cont" and not re.match(r"https?://", val):
            continue
        pg = page_text(url)
        cit = M.norm(x.get("citat") or "")
        probe = [cit[:80]] if len(cit) >= 20 else []
        probe += [M.norm(v) for v in re.findall(r"\d{4}", val + " " + (x.get("data") or ""))] if camp != "cont" else [M.norm(val.rstrip("/").split("/")[-1])]
        ok = bool(pg) and any(p and p in pg for p in probe)
        rec = {"id": s["id"], "camp": camp, "valoare": val if camp != "eveniment" else txt, "url": url,
               "titlu_sursa": (x.get("titlu_sursa") or urllib.parse.urlparse(url).netloc)[:120],
               "citat": (x.get("citat") or "")[:300], "sursa_tip": "Claude + web", "verificat": ok,
               "pagina_deschisa": pg is not None}
        if camp == "eveniment":
            rec["data"] = x.get("data", "")
            rec["text"] = txt
        if camp == "cont":
            rec["cont"] = {"platforma": x.get("platforma") or urllib.parse.urlparse(val).netloc, "nume": val.rstrip("/").split("/")[-1]}
        out.append(rec)
    return out


# ───────────────────────── propunerile ─────────────────────────

def site_link(pid):
    return f"{ADRESA}/persoane/{pid}/"


def proposal_text(rec, s):
    lab, unde = CAMP[rec["camp"]]
    head = f"🧩 <b>Date lipsă: propunere</b>\n<b>{E(s['nume'])}</b> · <a href=\"{site_link(s['id'])}\">{E(s['id'])}</a>\n\n"
    if rec["camp"] == "eveniment" or rec["camp"] == "regim":
        body = f"{E(lab)}: <b>{E(rec.get('data') or '')}</b> — {E(rec.get('text') or rec['valoare'])}"
    elif rec["camp"] == "link_mort":
        body = f"{E(lab)}:\n• mort: {E(rec['vechi'])}\n• arhivat: <a href=\"{E(rec['valoare'])}\">{E(rec['valoare'][:90])}</a>"
    elif rec["camp"] in ("portret", "sigla"):
        body = f"{E(lab)}: imaginea de mai sus (<a href=\"{E(rec['url'])}\">{E(rec['valoare'][:80])}</a>)"
    elif rec["camp"] == "cont":
        body = f"{E(lab)}: {E((rec.get('cont') or {}).get('platforma', ''))} <a href=\"{E(rec['valoare'])}\">{E(rec['valoare'])}</a>"
    else:
        body = f"{E(lab)}: <b>{E(rec['valoare'])}</b>"
    src = f"\n📎 Sursa: <a href=\"{E(rec['url'])}\">{E(rec.get('titlu_sursa') or rec['url'])}</a> · {E(rec['sursa_tip'])}"
    if rec.get("sursa2"):
        src += f" · <a href=\"{E(rec['sursa2'])}\">OpenSanctions</a>"
    if rec.get("citat"):
        src += f"\n<i>„{E(rec['citat'][:280])}”</i>"
    if rec["sursa_tip"] == "Claude + web":
        src += ("\n✔️ Verificat automat: valoarea apare în pagina sursei." if rec.get("verificat") else
                "\n⚠️ Pagina sursei nu a putut fi deschisă automat (sau nu conține citatul): verifică linkul înainte de „Aprob”.")
    if rec["sursa_tip"] == "Wikidata":
        src += "\nℹ️ Wikidata e o bază colaborativă: confirmă dacă e aceeași persoană/organizație."
    warn = "\n⚠️ Textul vorbește de condamnare: verifică dacă e definitivă (altfel „acuzat”)." if CONDAMN.search(rec.get("text") or rec["valoare"]) else ""
    return head + body + src + warn + f"\n\nLa „Aprob”, se adaugă pe site în {unde}."


def still_missing(rec, subs):
    s = next((x for x in subs if x["id"] == rec["id"]), None)
    if not s:
        return None
    if rec["camp"] == "link_mort" and SOCIAL.search(rec.get("vechi", "")):
        return None
    if rec["camp"] in ("regim", "link_mort"):
        return s if (rec["camp"] != "link_mort" or files_with(rec["vechi"])) else None
    if rec["camp"] == "eveniment":
        return s
    if rec["camp"] == "cont":
        return s if rec["valoare"].rstrip("/") not in {c.get("url", "").rstrip("/") for c in s["conturi"]} else None
    return s if rec["camp"] in gaps(s) else None


def send_photo(admin, url, caption):
    if admin is None or admin.dry:
        print(f"[fotografie] {url}: {caption}")
        return True
    return admin.api("sendPhoto", {"chat_id": admin.chat_id, "photo": url, "caption": caption, "parse_mode": "HTML"}) is not None


def daily(cfg, st, admin, ftm=None, offline=False):
    subs = subjects()
    by_id = {s["id"]: s for s in subs}
    pats = regime_patterns()
    queue = st.setdefault("coada", [])
    done = set(st.setdefault("respinse", [])) | set(st.setdefault("aplicate", []))
    pending = {p["cheie"] for p in st.setdefault("propuneri", {}).values() if p.get("stare") == "asteapta"}
    inq = {r["cheie"] for r in queue}

    def add(recs):
        n = 0
        for r in recs:
            r["cheie"] = key_of(r["id"], r["camp"], r.get("vechi") or r["valoare"] or r.get("text", ""))
            if r["cheie"] in done or r["cheie"] in pending or r["cheie"] in inq:
                continue
            r["gasit"] = today().isoformat()
            queue.append(r)
            inq.add(r["cheie"])
            n += 1
        return n
    found = {}
    if ftm and os.path.exists(ftm):
        try:
            found["OpenSanctions"] = add(find_opensanctions(ftm, subs, pats))
        except Exception as e:  # noqa: BLE001
            print(f"OpenSanctions: {e}", file=sys.stderr)
    if not offline:
        dl = dead_links()
        recs = []
        for url, ids in [x for x in dl.items() if not SOCIAL.search(x[0])][:15]:
            arch = wayback(url)
            if arch and ids[0] in by_id:
                recs.append({"id": ids[0], "camp": "link_mort", "vechi": url, "valoare": arch, "url": arch,
                             "titlu_sursa": "Internet Archive (Wayback Machine)", "sursa_tip": "Wayback", "verificat": True,
                             "toti": ids})
        found["Wayback"] = add(recs)
        # rotație: subiecții cu goluri, cei mai demult verificați întâi
        rot = st.setdefault("verificat_la", {})
        cand = sorted([s for s in subs if gaps(s)], key=lambda s: (rot.get(s["id"], {}).get("wikidata", ""), -len(gaps(s))))
        n = 0
        for s in cand[:int(cfg["subiecti_wikidata_zi"])]:
            try:
                n += add(wikidata(s))
            except Exception as e:  # noqa: BLE001
                print(f"Wikidata {s['id']}: {e}", file=sys.stderr)
            rot.setdefault(s["id"], {})["wikidata"] = today().isoformat()
            time.sleep(0.5)
        found["Wikidata"] = n
        cand = sorted([s for s in subs if [g for g in gaps(s) if g not in ("portret", "sigla")]],
                      key=lambda s: (rot.get(s["id"], {}).get("web", ""), -len(gaps(s))))
        n = 0
        for s in cand[:int(cfg["subiecti_claude_zi"])]:
            raw, urls = claude_deep(s, cfg, st)
            n += add(validate_deep(s, raw, urls))
            rot.setdefault(s["id"], {})["web"] = today().isoformat()
            st.setdefault("deep_jurnal", []).append({"zi": today().isoformat(), "id": s["id"], "gasiri": len(raw)})
            st["deep_jurnal"] = st["deep_jurnal"][-60:]
        found["Claude + web"] = n
    # trimite: sursele oficiale întâi, apoi cele verificate
    queue[:] = [r for r in queue if not (r["camp"] == "regim" and r.get("sursa_tip") == "OpenSanctions" and not r.get("regimuri"))]
    for r in queue:
        if r["camp"] == "loc_nasterii" and r.get("sursa_tip") == "OpenSanctions":
            r["valoare"] = loc_ro(r["valoare"])
    queue.sort(key=lambda r: (PRIORITATE.get(r["sursa_tip"], 9), not r.get("verificat"), r.get("gasit", "")))
    rank, seen_src = {}, {}
    for r in queue:  # a câta găsire din sursa ei → amestec: 1 OpenSanctions, 1 Wikidata, 1 Claude, apoi a doua din fiecare…
        seen_src[r["sursa_tip"]] = seen_src.get(r["sursa_tip"], 0) + 1
        rank[id(r)] = seen_src[r["sursa_tip"]]
    queue.sort(key=lambda r: (rank[id(r)], PRIORITATE.get(r["sursa_tip"], 9)))
    busy = {(p["rec"]["id"], p["rec"]["camp"]) for p in st["propuneri"].values() if p.get("stare") == "asteapta"}
    sent, keep, seenv = 0, [], set()
    for r in queue:
        s = still_missing(r, subs)
        if s is None:
            continue  # golul s-a completat între timp
        if r["camp"] not in ("eveniment", "link_mort", "cont"):
            v = (r["id"], r["camp"], M.norm(r["valoare"]))
            if v in seenv:
                continue  # aceeași valoare din altă intrare a listei
            seenv.add(v)
            if (r["id"], r["camp"]) in busy:
                keep.append(r)  # așteaptă decizia pentru același câmp
                continue
        if sent >= int(cfg["max_propuneri_zi"]):
            keep.append(r)
            continue
        tok = new_token(st)
        text = proposal_text(r, s)
        if r["camp"] in ("data_nasterii", "loc_nasterii", "cetatenie", "inregistrare", "infiintare"):
            alt = sorted({f"{x['valoare']} ({x['sursa_tip']})" for x in queue if x is not r and x["id"] == r["id"]
                          and x["camp"] == r["camp"] and M.norm(x["valoare"]) not in M.norm(r["valoare"])})
            if alt:  # surse care nu se potrivesc: le vede înainte de „Aprob”
                text = text.replace("\n\nLa „Aprob”", "\n⚠️ Alte surse indică: " + E("; ".join(alt[:3])) + "\n\nLa „Aprob”", 1)
        if r["camp"] in ("portret", "sigla") and r.get("imagine"):
            send_photo(admin, r["imagine"], f"🖼 {CAMP[r['camp']][0]} propus pentru <b>{E(s['nume'])}</b>")
        mid = admin.ask(text, [[("✅ Aprob", f"a:{tok}"), ("❌ Resping", f"r:{tok}")]]) if admin else 0
        if mid is None:
            keep.append(r)
            continue
        busy.add((r["id"], r["camp"]))
        st["propuneri"][tok] = {"cheie": r["cheie"], "msg": mid, "text": text, "stare": "asteapta",
                                "trimis": M.local().isoformat(timespec="minutes"), "rec": r}
        sent += 1
    st["coada"] = keep
    st["ultima_rulare"] = M.local().isoformat(timespec="minutes")
    tot = {}
    for s in subs:
        for g in gaps(s):
            tot[g] = tot.get(g, 0) + 1
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    note = (f"🧩 <b>Date lipsă în fișe</b> ({M.local().strftime('%d.%m.%Y %H:%M')})\n"
            f"Goluri: " + ", ".join(f"{CAMP[k][0]} {v}" for k, v in sorted(tot.items(), key=lambda x: -x[1])) + ".\n"
            f"Găsite azi: " + (", ".join(f"{k} {v}" for k, v in found.items()) or "—") + f"; propuse acum: {sent}"
            + (f"; la rând pentru zilele următoare: {len(keep)}" if keep else "") + ".\n"
            f"Căutare pe web (Claude) luna aceasta: {st.get('cost', {}).get(month, 0):.2f} $ din {float(cfg['buget_lunar_usd']):.2f} $.")
    if admin and (sent or st.get("nota_zi") != today().isoformat()):
        admin.send(note)
        st["nota_zi"] = today().isoformat()
    print(re.sub(r"<[^>]+>", "", note))
    return sent


def new_token(st):
    st["n"] = max(int(st.get("n", TOKEN_START)), TOKEN_START) + 1
    return f"p{st['n']}"


# ───────────────────────── aprobare ─────────────────────────

def save_image(url, dest):
    data = M.fetch(url, timeout=60, retries=2)
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        if im.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", im.size, "white")
            im = im.convert("RGBA")
            bg.paste(im, mask=im.split()[-1])
            im = bg
        im = im.convert("RGB")
        im.thumbnail((800, 800))
        im.save(dest, "JPEG", quality=88)
    except ImportError:
        if not data[:3] == b"\xff\xd8\xff":
            raise RuntimeError("Pillow lipsește și imaginea nu e JPEG")
        open(dest, "wb").write(data)


def add_source(p, url):
    if url and url not in (p.setdefault("sources", []) or []):
        p["sources"].append(url)


def apply_one(rec, who):
    pid, camp = rec["id"], rec["camp"]
    s = next((x for x in subjects() if x["id"] == pid), None)
    if s is None:
        return "subiectul nu mai există"
    pp = os.path.join(ROOT, "data", "persons", pid + ".json")
    p = load(pp, {}) or {"id": pid, "name": s["nume"]}
    lst_path = os.path.join(CONT, s["fisier"])
    lst = load(lst_path, [])
    c = next(x for x in lst if x["id"] == pid)
    sursa = {"titlu": rec.get("titlu_sursa") or rec["url"], "url": rec["url"]}
    if camp in ("data_nasterii", "loc_nasterii", "cetatenie"):
        field = {"data_nasterii": "birth_date", "loc_nasterii": "birth_place", "cetatenie": "citizenship"}[camp]
        if p.get(field):
            return "câmpul fusese completat între timp"
        p[field] = rec["valoare"]
        add_source(p, rec["url"])
        save(pp, p, indent=2)
    elif camp in ("inregistrare", "infiintare"):
        lab = "Înregistrare" if camp == "inregistrare" else "Înființare"
        c.setdefault("date_identificare", []).append([lab, rec["valoare"]])
        save(lst_path, lst)
    elif camp in ("portret", "sigla"):
        os.makedirs(os.path.join(CONT, "portrete"), exist_ok=True)
        fn = pid + ".jpg"
        save_image(rec.get("imagine") or rec["url"], os.path.join(CONT, "portrete", fn))
        c["portret"] = fn
        if camp == "sigla":
            c["logo"] = True
        c["sursa_portret"] = rec["url"]
        save(lst_path, lst)
    elif camp in ("eveniment", "regim"):
        ev = {"data": rec.get("data") or "", "text": rec.get("text") or rec["valoare"],
              "acuzare": camp == "regim" or bool(re.search(r"acuz|potrivit|învinuit|suspect", rec.get("text") or "", re.I)),
              "surse": [sursa] + list(rec.get("surse_extra") or []) + ([{"titlu": "OpenSanctions", "url": rec["sursa2"]}] if rec.get("sursa2") else [])}
        if "biografie" in c:
            c["biografie"].append(ev)
            c["biografie"].sort(key=lambda b: NS.iso(b.get("data", "")) or (b.get("data", "")[-4:]))
            save(lst_path, lst)
        else:
            bp = os.path.join(CONT, "biografii.json")
            bios = load(bp, {})
            bios.setdefault(pid, []).append(ev)
            save(bp, bios)
        if camp == "regim":
            regs = rec.get("regimuri") or [rec["valoare"]]
            if s["tip"] == "organizatie":
                c.setdefault("regimuri", []).extend([x for x in regs if x not in c["regimuri"]])
                save(lst_path, lst)
            else:
                p.setdefault("regimuri_extra", []).extend([x for x in regs if x not in p["regimuri_extra"]])
                add_source(p, rec["url"])
                save(pp, p, indent=2)
    elif camp == "cont":
        cp = os.path.join(CONT, "conturi.json")
        ct = load(cp, {})
        ent = ct.setdefault(pid, {"conturi": []})
        if rec["valoare"].rstrip("/") in {x.get("url", "").rstrip("/") for x in ent.get("conturi", [])}:
            return "contul era deja pe site"
        info = rec.get("cont") or {}
        ent.setdefault("conturi", []).append({
            "platforma": info.get("platforma", ""), "nume": info.get("nume", ""), "url": rec["valoare"], "rol": "personal",
            "verificare": "confirmat" if rec["sursa_tip"] == "Wikidata" else "probabil",
            "dovada": f"Indicat de {rec.get('titlu_sursa') or rec['sursa_tip']}; aprobat de utilizatoare la {today().strftime('%d.%m.%Y')}.",
            "surse": [sursa]})
        save(cp, ct)
    elif camp == "link_mort":
        old, new, n = rec["vechi"], rec["valoare"], 0
        for f in files_with(old):
            t = open(f, encoding="utf-8").read()
            t2 = t.replace(old, new).replace(old.replace("&", "&amp;"), new.replace("&", "&amp;")).replace(json.dumps(old)[1:-1], json.dumps(new)[1:-1])
            if t2 != t:
                open(f, "w", encoding="utf-8").write(t2)
                n += 1
        if not n:
            return "linkul nu mai apare în fișiere"
    return ""


def apply_approval(tok, choice, who, st):
    p = st.get("propuneri", {}).get(tok)
    if not p or p["stare"] != "asteapta":
        print("Nimic de aplicat (propunere necunoscută sau deja decisă).")
        return None
    p.update({"stare": choice, "decis": M.local().isoformat(timespec="minutes"), "de": who})
    if choice == "r":
        st.setdefault("respinse", []).append(p["cheie"])
        return {"stare": "r"}
    try:
        why = apply_one(p["rec"], who)
    except Exception as e:  # noqa: BLE001
        why = f"eroare: {e}"[:200]
    if why:
        p["nota"] = why
    else:
        st.setdefault("aplicate", []).append(p["cheie"])
    return {"stare": "a", "nota": why}


def announce(tok, st, admin):
    p = st.get("propuneri", {}).get(tok)
    if not p or p["stare"] == "asteapta" or p.get("anuntat"):
        return
    stamp = M.local().strftime("%d.%m.%Y %H:%M")
    who = f" ({E(p.get('de'))})" if p.get("de") else ""
    if p["stare"] == "r":
        verdict = f"❌ <b>Respinsă</b>: nu va mai fi propusă · {stamp}{who}"
    elif p.get("nota"):
        verdict = f"⚠️ <b>Aprobată, dar neaplicată</b>: {E(p['nota'])} · {stamp}{who}"
    else:
        verdict = f"✅ <b>Aprobată și adăugată</b> · {stamp}{who}\nApare pe site după reconstruire, în câteva minute."
    base = p["text"].split("\n\nLa „Aprob”")[0]
    if admin:
        admin.edit(p["msg"], base + "\n\n" + verdict)
    p["anuntat"] = True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--ftm", help="fișierul OpenSanctions descărcat de noi_sanctionati.py (NOI_FTM_PASTREAZA)")
    ap.add_argument("--aplica", nargs="+", metavar="ARG")
    ap.add_argument("--anunta", metavar="PROPUNERE")
    ap.add_argument("--goluri", action="store_true", help="doar lista golurilor")
    ap.add_argument("--fara-retea", action="store_true", help="doar OpenSanctions din fișier (teste)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = load(a.config, {})
    M.TZ = M.ZoneInfo(cfg.get("timezone", "Europe/Chisinau"))
    s = dict(DEFAULTS)
    s.update(cfg.get("date_lipsa") or {})
    if a.goluri:
        for x in subjects():
            g = gaps(x)
            if g:
                print(f"{x['id']}: {', '.join(CAMP[k][0] for k in g)}")
        return
    st = load(STATE, {}) or {}
    admin_id = M.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
    outbox = os.environ.get("MONITOR_OUTBOX") or os.path.join(HERE, "outbox")
    admin = M.Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), admin_id, a.dry_run, outbox) if admin_id else None
    if a.aplica:
        tok, choice = a.aplica[0], a.aplica[1] if len(a.aplica) > 1 else ""
        if not (re.fullmatch(r"p8\d{5}", tok) and choice in ("a", "r")):
            sys.exit(f"Apăsare necunoscută: {tok} {choice}")
        res = apply_approval(tok, choice, (a.aplica[2] if len(a.aplica) > 2 else "")[:60], st)
        save(STATE, st)
        print("Aplicat:", res)
        return
    if a.anunta:
        announce(a.anunta, st, admin)
        save(STATE, st)
        return
    daily(s, st, admin, a.ftm, offline=a.fara_retea)
    save(STATE, st)


if __name__ == "__main__":
    main()
