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
  python3 date_lipsa.py --raspuns                 un răspuns al ei din ciorne (workflow „raspuns-date”, pornit de Cloudflare)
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
    "cereri_zi": 3,               # 11.12.2026: câte mesaje „📝 Ajută la fișă” pe zi (la ele se răspunde cu poză/link/text)
    "cerere_pauza_zile": 14,      # același subiect nu e cerut din nou mai devreme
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
    "sursa": ("Sursă nouă", "lista de surse a fișei"),
}
PRIORITATE = {"OpenSanctions": 0, "Wayback": 1, "Wikidata": 2, "Claude + web": 3}
TRIMIS = "Trimis de utilizatoare"  # sursa_tip pentru ce trimite ea, ca răspuns în canalul de ciorne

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
    head = ("📥 <b>Am primit de la tine</b>\n" if rec.get("sursa_tip") == TRIMIS else "🧩 <b>Date lipsă: propunere</b>\n") + f"<b>{E(s['nume'])}</b> · <a href=\"{site_link(s['id'])}\">{E(s['id'])}</a>\n\n"
    if rec["camp"] == "eveniment" or rec["camp"] == "regim":
        body = f"{E(lab)}: <b>{E(rec.get('data') or '')}</b> — {E(rec.get('text') or rec['valoare'])}"
    elif rec["camp"] == "link_mort":
        body = f"{E(lab)}:\n• mort: {E(rec['vechi'])}\n• arhivat: <a href=\"{E(rec['valoare'])}\">{E(rec['valoare'][:90])}</a>"
    elif rec["camp"] in ("portret", "sigla") and rec.get("fisier"):
        body = f"{E(lab)}: fotografia trimisă de tine (mesajul la care răspund)"
    elif rec["camp"] in ("portret", "sigla"):
        body = f"{E(lab)}: imaginea de mai sus (<a href=\"{E(rec['url'])}\">{E(rec['valoare'][:80])}</a>)"
    elif rec["camp"] == "sursa":
        body = f"{E(lab)}: <a href=\"{E(rec['valoare'])}\">{E(rec['valoare'][:90])}</a>" + (f"\n<i>{E(rec['text'][:280])}</i>" if rec.get("text") else "")
    elif rec["camp"] == "cont":
        body = f"{E(lab)}: {E((rec.get('cont') or {}).get('platforma', ''))} <a href=\"{E(rec['valoare'])}\">{E(rec['valoare'])}</a>"
    else:
        body = f"{E(lab)}: <b>{E(rec['valoare'])}</b>"
    if rec["url"]:
        src = f"\n📎 Sursa: <a href=\"{E(rec['url'])}\">{E(rec.get('titlu_sursa') or rec['url'])}</a> · {E(rec['sursa_tip'])}"
    else:
        src = "\n📎 Sursa: trimisă de tine, fără link (poți răspunde din nou cu linkul sursei)"
    if rec.get("vechi_val"):
        src += f"\n♻️ Înlocuiește ce e acum pe site: {E(rec['vechi_val'][:120])}"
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
    web_azi = [j["id"] for j in st.get("deep_jurnal", []) if j.get("zi") == today().isoformat()]
    cerute = cereri(cfg, st, admin, subjects(), web_azi)
    tot = {}
    for s in subs:
        for g in gaps(s):
            tot[g] = tot.get(g, 0) + 1
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    note = (f"🧩 <b>Date lipsă în fișe</b> ({M.local().strftime('%d.%m.%Y %H:%M')})\n"
            f"Goluri: " + ", ".join(f"{CAMP[k][0]} {v}" for k, v in sorted(tot.items(), key=lambda x: -x[1])) + ".\n"
            f"Găsite azi: " + (", ".join(f"{k} {v}" for k, v in found.items()) or "—") + f"; propuse acum: {sent}"
            + (f"; la rând pentru zilele următoare: {len(keep)}" if keep else "") + ".\n"
            f"Căutare pe web (Claude) luna aceasta: {st.get('cost', {}).get(month, 0):.2f} $ din {float(cfg['buget_lunar_usd']):.2f} $." + ("\n📝 Ai date despre cineva? Răspunde (Reply) la un mesaj „Ajută la fișă” sau la o propunere, cu o poză, un link sau un text."
               if cerute or sent else ""))
    if admin and (sent or cerute or st.get("nota_zi") != today().isoformat()):
        admin.send(note)
        st["nota_zi"] = today().isoformat()
    print(re.sub(r"<[^>]+>", "", note))
    return sent


def new_token(st):
    st["n"] = max(int(st.get("n", TOKEN_START)), TOKEN_START) + 1
    return f"p{st['n']}"



# ───────────────────────── răspunsurile utilizatoarei (11.12.2026) ─────────────────────────
# Cerut: „un spațiu de răspuns ca să-ți pot livra (poze, surse etc.) pentru fișa OSINT, fără să revin în chat”.
# Cum: în canalul de ciorne, ea răspunde (Reply) la un mesaj „📝 Ajută la fișă” sau la o propunere „Date lipsă”, cu o
# fotografie, un link sau un text. Programul Cloudflare trimite răspunsul la workflow-ul „raspuns-date”, care îl
# înțelege (fotografie = portret / siglă; link Telegram/Facebook… = cont; data/locul nașterii, cetățenia; alt link =
# sursă sau eveniment în biografie) și răspunde sub mesajul ei cu propunerea + ✅ Aprob / ❌ Resping, ca la celelalte.
# Nimic nu ajunge pe site fără „Aprob”.

LINK = re.compile(r"https?://[^\s<>\"'»”)\]]+")
DATA_RX = r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})"
CERE = {"data_nasterii": "data nașterii", "loc_nasterii": "locul nașterii", "cetatenie": "cetățenia",
        "portret": "o fotografie (portret)", "sigla": "sigla", "inregistrare": "IDNO / nr. de înregistrare",
        "infiintare": "data înființării", "cont": "conturile publice (Telegram, Facebook…)",
        "eveniment": "evenimente pentru biografie (cu sursă)"}


def cereri(cfg, st, admin, subs, web_azi=()):
    """Mesajele „📝 Ajută la fișă”: câțiva subiecți pe zi, cu ce le lipsește; la ele se răspunde cu poză/link/text."""
    n = int(cfg.get("cereri_zi", 3))
    if not admin or n <= 0:
        return 0
    rec = st.setdefault("cereri", {})
    last = {}
    for c in rec.values():
        last[c["id"]] = max(last.get(c["id"], ""), c.get("zi", ""))
    prag = (today() - dt.timedelta(days=int(cfg.get("cerere_pauza_zile", 14)))).isoformat()
    cand = [x for x in subs if gaps(x) and last.get(x["id"], "") < prag]
    cand.sort(key=lambda x: (x["id"] not in web_azi, last.get(x["id"], ""), -len(gaps(x))))
    sent = 0
    for x in cand[:n]:
        lipsa = ", ".join(CERE.get(g, CAMP[g][0].lower()) for g in gaps(x))
        text = (f"📝 <b>Ajută la fișă: {E(x['nume'])}</b> · <a href=\"{site_link(x['id'])}\">{E(x['id'])}</a>\n"
                f"Lipsesc: {E(lipsa)}.\n"
                + ("Am căutat azi pe web și nu am găsit tot.\n" if x["id"] in web_azi else "")
                + "\n↩️ <b>Răspunde (Reply) la acest mesaj</b> cu o poză, un link sau un text. "
                  "Îți pregătesc completarea, iar pe site ajunge doar după „✅ Aprob”.")
        if admin.dry:
            admin.send(text)
            mid = 0
        else:
            res = admin.api("sendMessage", {"chat_id": admin.chat_id, "text": text, "parse_mode": "HTML",
                                            "link_preview_options": {"is_disabled": True}})
            mid = (res or {}).get("message_id")
            time.sleep(1.1)
            if not mid:
                continue
        rec[str(mid or f"dry{len(rec)}")] = {"id": x["id"], "zi": today().isoformat()}
        sent += 1
    if len(rec) > 400:  # doar cele mai noi
        for k in sorted(rec, key=lambda k: rec[k].get("zi", ""))[:len(rec) - 400]:
            del rec[k]
    return sent


def subject_for(reply_to, text, st, subs):
    """Despre cine e răspunsul: mesajul la care a răspuns (cerere sau propunere), altfel numărul fișei / numele din text."""
    by_id = {x["id"]: x for x in subs}
    if reply_to:
        c = (st.get("cereri") or {}).get(str(reply_to))
        if c and c["id"] in by_id:
            return by_id[c["id"]]
        for p in (st.get("propuneri") or {}).values():
            if str(p.get("msg")) == str(reply_to) and p["rec"]["id"] in by_id:
                return by_id[p["rec"]["id"]]
        ns = load(os.path.join(ROOT, "state", "noi_sanctionati.json"), {}) or {}
        for p in (ns.get("propuneri") or {}).values():
            if isinstance(p, dict) and str(p.get("msg")) == str(reply_to):
                for k in ("fisa", "id", "pid"):
                    if p.get(k) in by_id:
                        return by_id[p[k]]
    m = re.match(r"\s*#?\s*((?:[AaOo]\d{2})|\d{2})\b", text or "")
    if m:
        pre = m.group(1).upper() + "-"
        hit = [x for x in subs if x["id"].upper().startswith(pre)]
        if len(hit) == 1:
            return hit[0]
    t = M.norm(text or "")
    hit = [x for x in subs if any(len(M.norm(v)) > 6 and M.norm(v) in t for v in x["variante"])]
    return hit[0] if len(hit) == 1 else None


def tg_photo(admin, file_id, dest):
    """Descarcă fotografia trimisă în canal (cel mai mare format) și o salvează ca JPEG."""
    if file_id.startswith("file://"):  # teste
        save_image(file_id, dest)
        return True
    r = admin.api("getFile", {"file_id": file_id}) if admin and not admin.dry else None
    if not r or not r.get("file_path"):
        return False
    save_image(f"https://api.telegram.org/file/bot{admin.token}/{r['file_path']}", dest)
    return True


INTERPRET_SYSTEM = """Primești un mesaj scris de analista unui registru OSINT privat (persoane și organizații sancționate legate de Republica Moldova), trimis ca răspuns despre un subiect anume. Transformă-l în completări pentru fișa subiectului.
Reguli:
- Folosește DOAR ce scrie în mesaj. Nu inventa, nu adăuga cunoștințe proprii.
- camp: data_nasterii (valoare ZZ.LL.AAAA sau AAAA), loc_nasterii (în română: „Localitatea, raionul, Țara”), cetatenie (în română, ex. „Republica Moldova; Federația Rusă”), inregistrare / infiintare (doar organizații), cont (valoare = linkul contului propriu: Telegram, Facebook, Instagram, TikTok, X, YouTube, VK, OK), eveniment (un fapt datat pentru biografie: data ZZ.LL.AAAA sau LL.AAAA sau AAAA + text scurt în română, la persoana a treia, prudent: „este acuzat” dacă nu e condamnare definitivă), sursa (un link de articol/document fără un fapt clar de extras; valoare = linkul).
- url: linkul din mesaj care susține completarea (unul din „linkuri”), altfel gol. La „cont”, url = linkul contului.
- Un link de articol însoțit de un fapt datat → eveniment cu url = linkul. Un link de articol fără fapt → sursa.
- Nu extrage adrese de domiciliu, telefoane, e-mailuri, numere de pașaport.
- Dacă nu se poate extrage nimic, întoarce lista goală și explică pe scurt în „nelamurit”."""
INTERPRET_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["elemente", "nelamurit"], "properties": {
    "elemente": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                 "required": ["camp", "valoare", "data", "text", "url"], "properties": {
                     "camp": {"type": "string", "enum": ["data_nasterii", "loc_nasterii", "cetatenie", "inregistrare", "infiintare",
                                                         "cont", "eveniment", "sursa"]},
                     "valoare": {"type": "string"}, "data": {"type": "string"}, "text": {"type": "string"}, "url": {"type": "string"}}}},
    "nelamurit": {"type": "string"}}}


def reguli_text(text, links):
    """Înțelegere fără Claude (rezervă): datele clare cu cuvinte-cheie + linkurile."""
    out, t = [], text or ""
    m = re.search(r"(?:data\s+na[șş]terii|n[ăa]scut[ăa]?|born|родил[аc]?[сь]*|дата\s+рождения)\D{0,15}" + DATA_RX, t, re.I)
    if m:
        out.append({"camp": "data_nasterii", "valoare": f"{int(m.group(1)):02d}.{int(m.group(2)):02d}.{m.group(3)}"})
    m = re.search(r"loc(?:ul)?\s+na[șş]terii\s*[:\-–]\s*([^\n;]+)", t, re.I)
    if m:
        out.append({"camp": "loc_nasterii", "valoare": m.group(1).strip(" .")})
    m = re.search(r"cet[ăa][țţt]eni[ea]\s*[:\-–]\s*([^\n]+)", t, re.I)
    if m:
        out.append({"camp": "cetatenie", "valoare": m.group(1).strip(" .")})
    m = re.search(r"IDNO\D{0,5}(\d{13})", t)
    if m:
        out.append({"camp": "inregistrare", "valoare": "IDNO " + m.group(1)})
    for u in links:
        out.append({"camp": "cont" if SOCIAL.search(u) and not re.search(r"/(?:posts?|status|watch|reel|videos?)/|t\.me/[^/]+/\d+", u)
                    else "sursa", "valoare": u, "url": u})
    return out


def interpret(s, text, links, cfg, st):
    """Ce înseamnă mesajul ei pentru fișă: Claude (ieftin, o singură întrebare), cu rezerva pe reguli simple."""
    if not (text or "").strip():
        return [], ""
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    spent = float(st.setdefault("cost", {}).get(month, 0.0))
    if os.environ.get("ANTHROPIC_API_KEY") and spent < float(cfg["buget_lunar_usd"]) + 1.0:
        info = {"subiect": s["nume"], "tip": s["tip"], "id": s["id"], "goluri": gaps(s), "mesaj": text[:3000], "linkuri": links,
                "azi": today().strftime("%d.%m.%Y")}
        res = M._claude_json(INTERPRET_SYSTEM, json.dumps(info, ensure_ascii=False, indent=1), INTERPRET_SCHEMA,
                             cfg.get("model", DEFAULTS["model"]), max_tokens=4000, timeout=120)
        cost = sum(M.claude_cost(*u) for u in M.CLAUDE_USE)
        M.CLAUDE_USE.clear()
        st["cost"][month] = round(spent + cost, 4)
        if res is not None:
            return [x for x in res.get("elemente") or [] if isinstance(x, dict)], (res.get("nelamurit") or "").strip()
    return reguli_text(text, links), ""


def curat(x, links):
    """O completare din mesaj → înregistrare de propunere (fără date private, cu link doar din mesaj)."""
    camp = x.get("camp")
    val, txt, url = (x.get("valoare") or "").strip(), (x.get("text") or "").strip(), (x.get("url") or "").strip()
    if camp not in CAMP or PRIVAT.search(val + " " + txt):
        return None
    if url and url not in links:
        url = ""
    if camp in ("cont", "sursa"):
        val = val if val in links else url
        if not val:
            return None
        url = url or val
    if camp == "eveniment":
        if not (txt or val):
            return None
        txt = txt or val
        val = txt
    elif not val:
        return None
    if camp == "data_nasterii":
        m = re.fullmatch(DATA_RX, val)
        val = f"{int(m.group(1)):02d}.{int(m.group(2)):02d}.{m.group(3)}" if m else val
    rec = {"camp": camp, "valoare": val, "url": url, "titlu_sursa": urllib.parse.urlparse(url).netloc if url else "",
           "sursa_tip": TRIMIS, "verificat": True}
    if camp == "eveniment":
        rec.update({"data": (x.get("data") or "").strip(), "text": txt})
    if camp == "sursa" and txt:
        rec["text"] = txt
    if camp == "cont":
        rec["cont"] = {"platforma": re.sub(r"^www\.", "", urllib.parse.urlparse(val).netloc), "nume": val.rstrip("/").split("/")[-1]}
    if camp == "loc_nasterii":
        rec["valoare"] = loc_ro(val)
    return rec


def ask_reply(admin, text, rows, reply_to):
    """Ca admin.ask, dar sub mesajul ei (răspuns)."""
    if admin.dry:
        admin.send(f"[răspuns la mesajul {reply_to}]\n" + text + "\n" + "\n".join(" ".join(f"[{t}]" for t, _ in r) for r in rows))
        return 0
    p = {"chat_id": admin.chat_id, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    if rows:
        p["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": v} for t, v in r] for r in rows]}
    if reply_to:
        p["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
    res = admin.api("sendMessage", p)
    time.sleep(1.1)
    return res.get("message_id") if res else None


def raspuns(cfg, st, admin, msg_id, reply_to, text, foto):
    """Un răspuns al ei din canalul de ciorne → propuneri cu ✅ Aprob / ❌ Resping, puse sub mesajul ei."""
    done = st.setdefault("raspunsuri", [])
    if msg_id and str(msg_id) in done:
        print("Răspuns deja tratat.")
        return 0
    subs = subjects()
    s = subject_for(reply_to, text, st, subs)
    if s is None:
        ask_reply(admin, "🤔 Nu știu despre ce fișă e mesajul. Răspunde (Reply) la un mesaj „📝 Ajută la fișă” sau la o "
                         "propunere „Date lipsă”, ori începe textul cu numărul fișei (de exemplu <b>42</b> sau <b>O19</b>).", [], msg_id)
        done.append(str(msg_id))
        return 0
    links = list(dict.fromkeys(u.rstrip(".,;") for u in LINK.findall(text or "")))
    recs = []
    if foto:
        camp = "sigla" if s["tip"] == "organizatie" else "portret"
        os.makedirs(os.path.join(ROOT, "state", "primite"), exist_ok=True)
        rel = os.path.join("state", "primite", f"{s['id']}-{msg_id or 'test'}.jpg")
        try:
            ok = tg_photo(admin, foto, os.path.join(ROOT, rel))
        except Exception as e:  # noqa: BLE001
            print(f"fotografie: {e}", file=sys.stderr)
            ok = False
        if ok:
            r = {"camp": camp, "valoare": "fotografie trimisă", "fisier": rel, "url": links[0] if links else "",
                 "titlu_sursa": urllib.parse.urlparse(links[0]).netloc if links else "", "sursa_tip": TRIMIS, "verificat": True}
            if s["portret"]:
                r["vechi_val"] = f"{CAMP[camp][0].lower()}ul de acum"
            recs.append(r)
            if links:  # linkul din descrierea fotografiei e sursa ei, nu o completare separată
                text = LINK.sub(" ", text or "", count=1)
                links = links[1:]
        else:
            ask_reply(admin, "⚠️ Nu am putut descărca fotografia. Trimite-o din nou ca „Fotografie” (nu ca fișier) sau cu un link.", [], msg_id)
    elems, nelamurit = interpret(s, text, links, cfg, st)
    for x in elems:
        r = curat(x, links)
        if r:
            recs.append(r)
    sent = 0
    for r in recs:
        r["id"] = s["id"]
        r["cheie"] = key_of(r["id"], r["camp"], r.get("valoare") or r.get("text", ""))
        r["gasit"] = today().isoformat()
        field = {"data_nasterii": "birth_date", "loc_nasterii": "birth_place", "cetatenie": "citizenship"}.get(r["camp"])
        if field and s["p"].get(field):
            r["vechi_val"] = str(s["p"][field])
        tok = f"p7{int(msg_id or 0):06d}{sent}"  # din numărul mesajului ei: două răspunsuri trimise deodată nu se încurcă
        if tok in st["propuneri"] or sent > 9:
            continue
        ptext = proposal_text(r, s)
        mid = ask_reply(admin, ptext, [[("✅ Aprob", f"a:{tok}"), ("❌ Resping", f"r:{tok}")]], msg_id)
        if mid is None:
            continue
        st["propuneri"][tok] = {"cheie": r["cheie"], "msg": mid, "text": ptext, "stare": "asteapta",
                                "trimis": M.local().isoformat(timespec="minutes"), "rec": r, "raspuns_la": msg_id}
        sent += 1
    if not sent:
        why = f"\n<i>{E(nelamurit[:300])}</i>" if nelamurit else ""
        ask_reply(admin, f"🤔 Nu am găsit în mesaj ceva de pus în fișa <b>{E(s['nume'])}</b>.{why}\n"
                         "Exemple: o fotografie; „data nașterii 12.03.1975”; un link de articol cu faptul și data; "
                         "linkul canalului Telegram al persoanei.", [], msg_id)
    if msg_id:
        done.append(str(msg_id))
        st["raspunsuri"] = done[-300:]
    return sent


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
    if not rec["url"]:
        sursa = {"titlu": f"{TRIMIS} ({today().strftime('%d.%m.%Y')})", "url": ""}
    if camp in ("data_nasterii", "loc_nasterii", "cetatenie"):
        field = {"data_nasterii": "birth_date", "loc_nasterii": "birth_place", "cetatenie": "citizenship"}[camp]
        if p.get(field) and rec.get("sursa_tip") != TRIMIS:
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
        if rec.get("fisier"):  # fotografia trimisă de ea în ciorne (state/primite/)
            save_image("file://" + os.path.join(ROOT, rec["fisier"]), os.path.join(CONT, "portrete", fn))
        else:
            save_image(rec.get("imagine") or rec["url"], os.path.join(CONT, "portrete", fn))
        c["portret"] = fn
        if camp == "sigla":
            c["logo"] = True
        c["sursa_portret"] = rec["url"] or TRIMIS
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
            "verificare": "confirmat" if rec["sursa_tip"] in ("Wikidata", TRIMIS) else "probabil",
            "dovada": f"Indicat de {rec.get('titlu_sursa') or rec['sursa_tip']}; aprobat de utilizatoare la {today().strftime('%d.%m.%Y')}.",
            "surse": [sursa]})
        save(cp, ct)
    elif camp == "sursa":
        if rec["valoare"] in (p.get("sources") or []):
            return "sursa era deja în fișă"
        add_source(p, rec["valoare"])
        save(pp, p, indent=2)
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
    ap.add_argument("--imbina", metavar="FISIER", help="adaugă în stare propunerile p7… dintr-o copie (workflow „raspuns-date”)")
    ap.add_argument("--raspuns", action="store_true",
                    help="un răspuns al ei din ciorne (variabilele RASPUNS_MSG, RASPUNS_LA, RASPUNS_TEXT, RASPUNS_FOTO)")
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
        if not (re.fullmatch(r"p8\d{5}|p7\d{7}", tok) and choice in ("a", "r")):
            sys.exit(f"Apăsare necunoscută: {tok} {choice}")
        res = apply_approval(tok, choice, (a.aplica[2] if len(a.aplica) > 2 else "")[:60], st)
        save(STATE, st)
        print("Aplicat:", res)
        return
    if a.imbina:  # după un răspuns: propunerile noi intră în starea cea mai nouă (altă rulare poate fi salvată între timp)
        nou = load(a.imbina, {}) or {}
        for tok, p in (nou.get("propuneri") or {}).items():
            if tok.startswith("p7"):
                st.setdefault("propuneri", {}).setdefault(tok, p)
        st["raspunsuri"] = list(dict.fromkeys((st.get("raspunsuri") or []) + (nou.get("raspunsuri") or [])))[-300:]
        for m, v in (nou.get("cost") or {}).items():
            st.setdefault("cost", {})[m] = max(float(st["cost"].get(m, 0)), float(v))
        save(STATE, st)
        return
    if a.raspuns:
        n = raspuns(s, st, admin, os.environ.get("RASPUNS_MSG", "").strip(), os.environ.get("RASPUNS_LA", "").strip(),
                    os.environ.get("RASPUNS_TEXT", ""), os.environ.get("RASPUNS_FOTO", "").strip())
        save(STATE, st)
        print(f"Propuneri din răspuns: {n}")
        return
    if a.anunta:
        announce(a.anunta, st, admin)
        save(STATE, st)
        return
    daily(s, st, admin, a.ftm, offline=a.fara_retea)
    save(STATE, st)


if __name__ == "__main__":
    main()
