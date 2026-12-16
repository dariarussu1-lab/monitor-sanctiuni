#!/usr/bin/env python3
"""Monitorizare sancțiuni RM 2026 → canal Telegram închis.

Ce face, la fiecare rulare:
  1. Descarcă listele de sancțiuni configurate (UE, OFAC, Regatul Unit, Canada...),
     păstrează doar înregistrările care corespund persoanelor din persons.json
     (sau unui filtru de program/țară) și le compară cu instantaneul anterior:
     ADĂUGAT / MODIFICAT / ELIMINAT.
  2. Citește fluxuri RSS (Google News pe nume, StopFals, Cu Sens, EUR-Lex etc.)
     și reține articolele noi care menționează o persoană urmărită.
  3. Urmărește pagini web (Monitorul Oficial, SPCSB, Consiliul UE...) și
     semnalează când conținutul se schimbă, cu rândurile noi apărute.
  4. Trimite noutățile în canalul Telegram (bot administrator al canalului).

Fără TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID rulează în mod „dry-run”:
mesajele sunt afișate și salvate în outbox/, nimic nu e trimis.

Prima rulare pentru fiecare sursă creează doar instantaneul de bază (nu publică),
ca să nu inunde canalul cu tot istoricul.

Dependențe: numai biblioteca standard Python 3.9+.
"""
import argparse
import csv
import datetime as dt
import email.utils
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "sanctions-monitor/1.0 (+research; contact via config)"
TG_LIMIT = 4000
TG_VISIBLE_LIMIT = 4000  # Telegram numără 4096 caractere vizibile; linkurile HTML nu intră în calcul
TG_CAPTION_LIMIT = 1000  # legenda unei fotografii: cel mult 1024 caractere vizibile
TZ = ZoneInfo("Europe/Chisinau")  # ora afișată în mesaje (se poate schimba din config: "timezone")
DATA = os.environ.get("MONITOR_DATA") or os.path.join(HERE, "data")


def local(t=None):
    """Ora Chișinăului (sau fusul din config) pentru un moment dat; implicit acum."""
    t = t or dt.datetime.now(dt.timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(TZ)

# ───────────────────────── normalizare și potrivirea numelor ─────────────────────────

_TRANSLATE = str.maketrans({"ş": "s", "ș": "s", "ţ": "t", "ț": "t", "ă": "a", "â": "a", "î": "i",
                            "ё": "е", "й": "и"})


def norm(s):
    s = (s or "").lower().translate(_TRANSLATE)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", s).strip()


def _forms(tok):
    """Formele declinate ale unui cuvânt din nume: Irina → Irinei, Șor → Шора/Шору, Плахотнюк → Плахотнюка."""
    out = {tok}
    if re.search(r"[а-я]", tok):
        if tok.endswith(("а", "я")):
            out |= {tok[:-1] + e for e in ("ы", "и", "е", "у", "ю", "ой", "ей")}
        elif tok.endswith("ий"):
            out |= {tok[:-2] + e for e in ("ого", "ому", "им", "ом")}
        elif tok.endswith("ая"):
            out |= {tok[:-2] + e for e in ("ой", "ую")}
        elif re.search(r"[бвгджзклмнпрстфхцчшщ]$", tok):
            out |= {tok + e for e in ("а", "у", "ом", "е", "ым")}
    else:
        if tok.endswith("a"):
            out |= {tok[:-1] + "ei", tok + "i"}
        elif re.search(r"[bcdfghjklmnprstvz]$", tok):
            out.add(tok + "ului")
        elif tok.endswith("u"):
            out.add(tok + "lui")
    return frozenset(out)


# Cuvinte care leagă o știre de Republica Moldova. Se cer când persoana e găsită doar după numele de familie
# („Tauber” apare și în „Rothenburg ob der Tauber”) sau când numele complet e frecvent și în alte țări
# („Alina Juc”, „Alexei Lungu”): fără unul dintre ele, potrivirea nu contează.
MD_CONTEXT = [norm(w) for w in (
    "moldov", "moldav", "молдов", "молдав", "md", "шора", "шору", "шором", "sorului", "popsoi", "попшо", "румын", "chisin", "кишин", "gagauz", "găgăuz", "гагауз", "comrat", "комрат", "transnistr",
    "приднестр", "tiraspol", "тирасп", "balti", "бельц", "orhei", "орхе", "taraclia", "тараклия", "ceadir", "чадыр",
    "sanct", "санкц", "dosar", "procur", "прокур", "instant", "judecat", "condamn", "осужд", "приговор", "arest", "арест",
    "retinut", "reținut", "задерж", "perchez", "обыск", "cna", "anticorup", "антикорр", "spcsb", "pcco",
    "partid", "партии", "партия", "deputat", "депутат", "bascan", "башкан", "alegeri", "выбор", "evrazia", "евразия",
    "victorie", "pobeda", "renaste", "возрожд", "sor", "шор", "plahotniuc", "плахотн", "dodon", "додон", "sandu", "санду",
    "frauda bancar", "miliard", "миллиард", "fugar", "беглый", "cetatenie", "гражданств", "extrad", "экстрад",
    "finantare ilegal", "незаконн", "corup", "коррупц", "spalare", "отмыв", "interpol", "интерпол",
    "curtea", "apel", "audiat", "inchisoare", "detentie", "penitenc", "заключ", "колони", "gratier", "помилов", "суд", "суда", "суде", "суду", "lei", "pas", "psrm", "pcrm",
    # publicații din Moldova (numele lor apare în rezumatul Google News)
    "unimedia", "tv8", "zdg", "ziarul de garda", "newsmaker", "moldpres", "agora", "deschide", "diez", "point",
    "stopfals", "cu sens", "rise", "europa libera", "radio chisinau", "nokta", "ziarul national", "timpul", "jurnal",
    "infotag", "noi", "realitatea", "ipn", "kp", "sputnik", "bani", "mold street", "tvr moldova", "pro tv")]


def nkey(n):
    """Ordinea persoanelor: întâi cele din registru (numere 1, 2…), apoi cele aprobate ulterior („A01”, „A02”…).
    Numerele și textele nu pot fi comparate direct în Python, de aici cheia comună."""
    return (1, str(n)) if isinstance(n, str) else (0, "%06d" % n)


class Matcher:
    """Potrivește o persoană dacă toate cuvintele unei variante apar ca un grup de cuvinte
    consecutive (în orice ordine, și în forme declinate: „Irinei Vlah”, „Плахотнюка”) în text.
    Variantele dintr-un singur cuvânt (nume de familie rare, ex. „Plahotniuc”) sunt folosite doar
    pentru știri, nu pentru listele de sancțiuni. Pentru numele din liste e suficient ca toate
    cuvintele variantei să fie prezente."""

    def __init__(self, persons):
        self.persons = persons
        self.variants = []   # (persoană, cuvinte) – minimum 2 cuvinte, pentru liste
        self.text_variants = []  # (persoană, [forme per cuvânt]) – și nume de familie singure, pentru știri
        for p in persons:
            for v in p["variants"] + p.get("surnames", []):
                toks = norm(v).split()
                if len(toks) >= 2 and v in p["variants"]:
                    self.variants.append((p, toks))
                if toks:
                    need_md = len(toks) == 1 or bool(p.get("context_moldova"))
                    self.text_variants.append((p, [_forms(t) for t in toks], need_md))
        self.ctx = {p["n"]: [norm(c) for c in p.get("context_required", [])] for p in persons}
        # expresii care conțin numele dar nu sunt despre persoană (ex. „Eastern Shore” pentru Șor), aprobate de utilizatoare
        self.excl = {p["n"]: [norm(x) for x in p.get("excluse_text", []) if norm(x)] for p in persons}
        # entități ale căror știri obișnuite rămân doar în dosar (config: „doar_dosar” în persoane_auto.json)
        self.doar_dosar = {p["n"] for p in persons if p.get("doar_dosar")}

    def in_name(self, name):
        """Pentru câmpul de nume al unei liste de sancțiuni."""
        toks = set(norm(name).split())
        # omonim cu alt patronimic (ex. „KALININ, Aleksandr Olegovich” pe lista SUA): expresiile din excluse_text
        # care se regăsesc integral în numele din listă scot persoana
        return sorted({p["n"] for p, v in self.variants if set(v) <= toks
                       and not any(set(e.split()) <= toks for e in self.excl.get(p["n"], []) if len(e.split()) >= 2)}, key=nkey)

    @staticmethod
    def _window_match(window, forms):
        left = list(window)
        for f in forms:
            i = next((j for j, t in enumerate(left) if t in f), None)
            if i is None:
                return False
            left.pop(i)
        return True

    def in_text(self, text):
        """Pentru titluri și rezumate de știri: cuvinte vecine, în orice ordine, și în forme declinate."""
        toks = norm(text).split()
        nt = " " + " ".join(toks) + " "
        hits = set()
        md = any((" " + c + " " if len(c) <= 4 else " " + c) in nt for c in MD_CONTEXT)
        for p, forms, need_md in self.text_variants:
            if p["n"] in hits or (need_md and not md):
                continue
            ptoks = toks
            if self.excl.get(p["n"]):
                s_ = nt
                for e in self.excl[p["n"]]:
                    s_ = s_.replace(" " + e + " ", " ")
                ptoks = s_.split()
            k = len(forms)
            for i in range(len(ptoks) - k + 1):
                if self._window_match(ptoks[i:i + k], forms):
                    ctx = self.ctx.get(p["n"])
                    if not ctx or any(" " + c in nt for c in ctx):
                        hits.add(p["n"])
                    break
        return sorted(hits, key=nkey)

    @staticmethod
    def md_context(text):
        """Doar geografia (nu și cuvintele despre sancțiuni din MD_CONTEXT): textul vorbește despre Republica Moldova?"""
        nt = " " + " ".join(norm(text).split()) + " "
        return any(" " + norm(c) in nt for c in ("moldov", "moldav", "молдов", "молдав", "chisin", "кишин", "gagauz",
                                                 "гагауз", "transnistr", "приднестр"))

    def name_of(self, n):
        return next((p["name"] for p in self.persons if p["n"] == n), str(n))


# ───────────────────────── rețea ─────────────────────────

def fetch(url, timeout=60, retries=3):
    if url.startswith("file://"):
        with open(url[7:], "rb") as f:
            return f.read()
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 ** i)
    raise RuntimeError(f"descărcare eșuată {url}: {last}")


def strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ───────────────────────── parsere liste de sancțiuni ─────────────────────────
# Fiecare parser întoarce o listă de înregistrări:
#   {"id", "names": [...], "programme", "date", "details": {...}, "url"}

def parse_eu_fsf(data, cfg):
    root = strip_ns(ET.fromstring(data))
    out = []
    for e in root.iter("sanctionEntity"):
        names = [a.get("wholeName") for a in e.iter("nameAlias") if a.get("wholeName")]
        regs = [{"programme": r.get("programme"), "number": r.get("numberTitle"),
                 "date": r.get("publicationDate"), "url": r.get("publicationUrl")}
                for r in e.iter("regulation")]
        progs = sorted({r["programme"] for r in regs if r["programme"]})
        births = sorted({b.get("birthdate") for b in e.iter("birthdate") if b.get("birthdate")})
        remark = " ".join((x.text or "").strip() for x in e.iter("remark"))
        out.append({
            "id": "EU-" + (e.get("logicalId") or digest(names)),
            "names": names,
            "programme": ",".join(progs),
            "date": e.get("designationDate") or min((r["date"] or "" for r in regs), default=""),
            "details": {"acte": [r["number"] for r in regs if r["number"]], "nașteri": births,
                        "motivare": remark[:600]},
            "url": next((r["url"] for r in reversed(regs) if r["url"]), ""),
        })
    return out


def parse_ofac_csv(data, cfg):
    # sdn.csv: ent_num, SDN_Name, SDN_Type, Program, Title, Call_Sign, Vess_type, Tonnage, GRT,
    #          Vess_flag, Vess_owner, Remarks  (fără antet; „-0- ” = gol)
    out = []
    text = data.decode("latin-1")
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 12 or not row[0].strip().isdigit():
            continue
        clean = [c.strip() if c.strip() != "-0-" else "" for c in row]
        remarks = clean[11]
        aliases = re.findall(r"a\.k\.a\.\s*'([^']+)'", remarks)
        out.append({
            "id": "OFAC-" + clean[0],
            "names": [clean[1]] + aliases,
            "programme": clean[3],
            "date": "",
            "details": {"tip": clean[2], "observații": remarks[:600]},
            "url": "https://sanctionssearch.ofac.treas.gov/Details.aspx?id=" + clean[0],
        })
    return out


def parse_csv(data, cfg):
    """CSV generic cu antet (ex. Lista UK). În config: id_column, name_columns, programme_column,
    date_column, skip_rows, encoding."""
    text = data.decode(cfg.get("encoding", "utf-8-sig"), errors="replace")
    lines = text.splitlines()[cfg.get("skip_rows", 0):]
    rows = list(csv.DictReader(lines))
    grouped = {}
    for r in rows:
        rid = (r.get(cfg.get("id_column", ""), "") or "").strip() or digest(r)
        name = " ".join((r.get(c) or "").strip() for c in cfg["name_columns"]).strip()
        g = grouped.setdefault(rid, {"id": cfg["key"].upper() + "-" + rid, "names": [], "programme": "",
                                     "date": "", "details": {}, "url": cfg.get("record_url", "")})
        if name and name not in g["names"]:
            g["names"].append(name)
        if cfg.get("programme_column"):
            g["programme"] = (r.get(cfg["programme_column"]) or "").strip()
        if cfg.get("date_column"):
            g["date"] = (r.get(cfg["date_column"]) or "").strip()
        for c in cfg.get("detail_columns", []):
            if r.get(c):
                g["details"][c] = r[c].strip()[:400]
    return list(grouped.values())


def parse_canada_xml(data, cfg):
    root = strip_ns(ET.fromstring(data))
    out = []
    for rec in root.iter("record"):
        # Etichetele sunt bilingve, ex. „Country-Pays”, „LastName-NomDeFamille”: păstrăm partea engleză.
        f = {c.tag.split("-")[0]: (c.text or "").strip() for c in rec}
        name = " ".join(x for x in [f.get("GivenName", ""), f.get("LastName", "")] if x) or f.get("EntityOrShip", "")
        names = [name] + [a.strip() for a in re.split(r"[;,]", f.get("Aliases", "")) if a.strip()]
        rid = "CA-" + "-".join(x for x in [f.get("Country", ""), f.get("Schedule", ""), f.get("Item", "")] if x)
        if f.get("DateOfBirthOrShipBuildDate"):
            f["_dob"] = f["DateOfBirthOrShipBuildDate"]
        out.append({"id": rid if rid != "CA-" else "CA-" + digest(f), "names": names,
                    "programme": f.get("Country", ""), "date": f.get("DateOfListing", ""),  # noqa
                    "details": {"anexă": f.get("Schedule", ""), "poziție": f.get("Item", "")},
                    "dob": f.get("_dob", ""),  # 11.12.2026: doar pentru verificarea identității (nu intră în amprentă)
                    "url": cfg.get("record_url", "")})
    return out


PARSERS = {"eu_fsf_xml": parse_eu_fsf, "ofac_csv": parse_ofac_csv, "csv": parse_csv,
           "canada_xml": parse_canada_xml}


# ───────────────────────── tipuri de surse ─────────────────────────

def run_sanctions_list(src, matcher, state):
    data = fetch(src["url"], timeout=src.get("timeout", 180))
    records = PARSERS[src["parser"]](data, src)
    prog_filter = [p.lower() for p in src.get("programme_filter", [])]
    # 08.12.2026 (cerut de utilizatoare): orice înregistrare legată de Republica Moldova (cetățenie, sediu, act de
    # identitate moldovenesc), în orice regim, ex. desemnările OFAC pe Iran din 08.12.2026 (Alina Samson, Zolos Shipping)
    text_filter = [re.compile(t, re.I) for t in src.get("text_filter", [])]
    keep, by_text = {}, set()
    unconf, homonyms = {}, {}  # 11.12.2026: identitate neconfirmată / omonim (altă dată a nașterii)
    all_ids = {r["id"] for r in records}
    for r in records:
        hits = sorted({n for nm in r["names"] for n in matcher.in_name(nm)}, key=nkey)
        # 11.12.2026: „Alexandr Kalinin” din registru (n. 16.02.1977) a fost potrivit după nume cu doi omonimi de pe
        # lista SUA (n. 1983 și n. 1974). Potrivirea după nume se verifică acum cu data nașterii: altă dată = omonim
        # (scos), dată lipsă = identitate neconfirmată (doar în canalul de ciorne, pentru verificare)
        hits, unc, hom = list_identity(r, hits, matcher)
        if unc:
            unconf[r["id"]] = unc
        if hom:
            homonyms[r["id"]] = (r, hom)
        prog_hit = any(pf in (r["programme"] or "").lower() for pf in prog_filter)
        hay = " ".join(str(v) for v in (r.get("details") or {}).values())
        text_hit = any(t.search(hay) for t in text_filter)
        if hits or prog_hit or text_hit:
            r["persons"] = hits
            r["hash"] = list_fingerprint(r)
            keep[r["id"]] = r
            if text_hit and not hits and not prog_hit:
                by_text.add(r["id"])
                r["md"] = True

    if len(keep) < src.get("expect_min", 0):
        # Protecție: prea puține potriviri înseamnă aproape sigur format schimbat sau descărcare ratată.
        raise RuntimeError(f"doar {len(keep)} înregistrări relevante (minim așteptat {src['expect_min']}); "
                           "verifică formatul listei; instantaneul anterior a fost păstrat")
    key = "list:" + src["key"]
    prev = state.get(key)
    state[key] = keep
    # 04.12.2026: persoanele/entitățile urmărite la instantaneul anterior. O entitate adăugată acum în
    # monitorizare (ex. organizațiile din PR #83–85) are în liste desemnări vechi: prima lor citire e doar
    # instantaneu, nu „adăugare” publicată în canal
    pkey = "listp:" + src["key"]
    cur_p = sorted({str(p["n"]) for p in matcher.persons})
    seen_p = set(state.get(pkey) or cur_p)
    state[pkey] = cur_p
    # prima rulare cu un filtru de text nou: desemnările moldovenești deja existente intră doar în instantaneu
    fkey = "listf:" + src["key"]
    fsig = "|".join(src.get("text_filter", []))
    filtru_nou = state.get(fkey, "") != fsig
    state[fkey] = fsig
    # 11.12.2026: variantele de nume / expresiile excluse ale unei persoane s-au schimbat (ex. fișa 42 completată):
    # înregistrările care abia acum se potrivesc (sau nu se mai potrivesc) NU sunt desemnări noi sau radieri
    skey = "listsig:" + src["key"]
    cur_sig = {str(p["n"]): person_sig(p) for p in matcher.persons}
    old_sig = state.get(skey) or cur_sig
    changed = {n for n, sg in cur_sig.items() if n in old_sig and old_sig[n] != sg}
    state[skey] = cur_sig
    # OFAC: numerele înregistrărilor cresc; o înregistrare veche (număr ≤ maximul văzut) nu e o desemnare nouă
    mkey = "listmax:" + src["key"]
    nums = [list_num(x) for x in all_ids if list_num(x)]
    prev_max = state.get(mkey)
    if nums:
        state[mkey] = max(nums + [prev_max or 0])
    okey = "listom:" + src["key"]
    seen_om = state.get(okey)
    state[okey] = sorted(set(seen_om or []) | set(homonyms))
    if prev is None:
        return [], f"{len(keep)} înregistrări relevante (instantaneu inițial, nimic publicat)"

    max_days = src.get("publish_max_days") or LIST_PUBLISH_MAX_DAYS
    events, first_read, old = [], 0, 0
    for rid, r in keep.items():
        if rid not in prev:
            if r["persons"] and not any(str(n) in seen_p for n in r["persons"]):
                first_read += 1  # entitate nou urmărită: desemnare existentă, nu noutate
                continue
            if rid in by_text and filtru_nou:
                first_read += 1  # filtru de text abia pornit: desemnare existentă, nu noutate
                continue
            if r["persons"] and any(str(n) in changed for n in r["persons"]):
                first_read += 1  # potrivire nouă după schimbarea variantelor de nume: nu e o desemnare nouă
                continue
            d = list_date(r.get("date"))
            if d and (dt.date.today() - d).days > max_days:
                old += 1  # desemnare veche apărută abia acum în potriviri: doar în instantaneu
                continue
            if not d and prev_max and list_num(rid) and list_num(rid) <= prev_max:
                old += 1  # înregistrare existentă de mult în listă (OFAC), abia acum potrivită: nu e desemnare nouă
                continue
            events.append(("ADĂUGARE", src, r, None))
        elif list_fingerprint(prev[rid]) != r["hash"]:
            events.append(("MODIFICARE", src, r, prev[rid]))
    for rid, r in prev.items():
        if rid not in keep:
            if rid in all_ids:
                continue  # înregistrarea e încă în listă, doar nu se mai potrivește (omonim scos): nu e o radiere
            if r.get("persons") and not any(str(n) in cur_p for n in r["persons"]):
                continue  # persoana nu mai e urmărită (sau expresie exclusă): nu e o radiere din listă
            if filtru_nou and not r.get("persons"):
                continue  # filtrul s-a schimbat: înregistrarea nu mai e selectată, nu e o radiere din listă
            events.append(("ELIMINARE", src, r, None))
    for ev in events:  # potrivire doar după nume, fără dată a nașterii de comparat: doar în ciorne
        if ev[2]["id"] in unconf:
            ev[2]["_neconfirmat"] = unconf[ev[2]["id"]]
    out = fmt_list_events(events, matcher)
    if seen_om is not None:  # omonimi văzuți prima dată: un semnal în ciorne (nu se publică, nu intră în dosar)
        for rid, (r, hom) in homonyms.items():
            if rid not in seen_om:
                out.append(fmt_homonym(src, r, hom, matcher))
    for r in keep.values():
        r.pop("_neconfirmat", None)
    note = f"{len(keep)} relevante, {len(events)} schimbări"
    if first_read or old:
        note += f" ({first_read} la prima citire a unor entități noi, {old} desemnări mai vechi de {max_days} zile: nepublicate)"
    if homonyms:
        note += f"; {len(homonyms)} omonimi ignorați (altă dată a nașterii)"
    return out, note


# ───────────── identitatea în listele de sancțiuni (11.12.2026, după eroarea Kalinin) ─────────────
_MON = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_dobs(text):
    """Toate datele (an, lună|None, zi|None) dintr-un text: 1977-02-16, 16.02.1977, 16/02/1977, 16 Feb 1977, Feb 1977, 1977."""
    out, t = set(), str(text or "")
    for y, mo, d in re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", t):
        out.add((int(y), int(mo), int(d)))
    t = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", t)
    for d, mo, y in re.findall(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b", t):
        out.add((int(y), int(mo), int(d)))
    t = re.sub(r"\b\d{1,2}[./]\d{1,2}[./]\d{4}\b", " ", t)
    for d, mo, y in re.findall(r"\b(?:(\d{1,2}) )?([A-Za-z]{3})[a-z]* (\d{4})\b", t):
        if mo.lower() in _MON:
            out.add((int(y), _MON[mo.lower()], int(d) if d else None))
    t = re.sub(r"\b(?:\d{1,2} )?[A-Za-z]{3}[a-z]* \d{4}\b", " ", t)
    for y in re.findall(r"\b(19\d{2}|20[0-2]\d)\b", t):
        out.add((int(y), None, None))
    return out


def record_dobs(r):
    """Datele nașterii dintr-o înregistrare de listă (OFAC: „DOB …” din observații; UE: „nașteri”; Canada: „dob”)."""
    det = r.get("details") or {}
    out = set()
    for seg in re.findall(r"\bDOB ([^;]+)", str(det.get("observații", ""))):
        out |= parse_dobs(seg)
    for b in det.get("nașteri") or []:
        out |= parse_dobs(b)
    out |= parse_dobs(r.get("dob", ""))
    return out


_BIRTHS = {}


def person_births(p):
    """Data nașterii din fișa persoanei (data/persons/<id>.json, câmpul birth_date; sau „birth_date” din persons.json)."""
    key = p.get("id") or str(p.get("n"))
    if key not in _BIRTHS:
        txt = p.get("birth_date") or ""
        path = os.path.join(HERE, "data", "persons", f"{p.get('id', '')}.json")
        if not txt and p.get("id") and os.path.exists(path):
            txt = (load_json(path, {}) or {}).get("birth_date") or ""
        _BIRTHS[key] = {x for x in parse_dobs(txt) if x[1]}  # doar date complete (ziua/luna), nu ani izolați din text
    return _BIRTHS[key]


def same_birth(a, b):
    return a[0] == b[0] and (a[1] is None or b[1] is None or (a[1] == b[1] and (a[2] is None or b[2] is None or a[2] == b[2])))


def list_identity(r, hits, matcher):
    """Verifică persoanele potrivite după nume cu data nașterii. Întoarce (păstrate, neconfirmate, omonimi).
    Organizațiile (O…) nu au dată a nașterii: rămân ca înainte."""
    rd = record_dobs(r)
    keep, unc, hom = [], [], []
    for n in hits:
        p = next((x for x in matcher.persons if x["n"] == n), None)
        if p is None or str(n).startswith("O"):
            keep.append(n)
            continue
        if not rd:
            keep.append(n)
            if str((r.get("details") or {}).get("tip", "")).lower() == "individual":
                unc.append(n)  # persoană fizică pe lista SUA fără dată a nașterii: doar după nume, de verificat
            continue
        pb = person_births(p)
        if not pb:
            keep.append(n)
            unc.append(n)
        elif any(same_birth(a, b) for a in rd for b in pb):
            keep.append(n)
        else:
            hom.append(n)
    return keep, unc, hom


def person_sig(p):
    return digest({"v": sorted(p.get("variants") or []), "e": sorted(p.get("excluse_text") or [])})


def list_num(rid):
    m_ = re.fullmatch(r"OFAC-(\d+)", rid or "")
    return int(m_.group(1)) if m_ else 0


def _fmt_dobs(ds):
    return ", ".join(sorted(f"{d:02d}.{mo:02d}.{y}" if d else (f"{mo:02d}.{y}" if mo else str(y)) for y, mo, d in ds)) or "necunoscută"


def fmt_homonym(src, r, hom, matcher):
    """Mesaj pentru canalul de ciorne: un nume din registru apare în listă, dar data nașterii diferă (omonim)."""
    flag, country, _, _, short = list_meta(src)
    who = "; ".join(f"{matcher.name_of(n)} (fișa: n. {_fmt_dobs(person_births(next(x for x in matcher.persons if x['n'] == n)))})"
                    for n in hom)
    name = _clean_name((r.get("names") or ["?"])[0])
    url = r.get("url") or ""
    link = f'<a href="{esc(url)}">{esc(name)}</a>' if url else esc(name)
    return {"type": "list", "persons": [], "quiet": "identitate",
            "text": f"{flag} <b>Omonim ignorat în {esc(short)}</b>\n{link}, n. {esc(_fmt_dobs(record_dobs(r)))}, "
                    f"are același nume ca {esc(who)}. Data nașterii diferă, deci nu s-a publicat nimic. "
                    "Dacă totuși e aceeași persoană, corectați data nașterii în fișă."}


def _norm_names(names):
    return sorted({_clean_name(x) for x in names or [] if _clean_name(x)})


def list_fingerprint(r):
    """Amprenta unei înregistrări din listă. 07.12.2026: UE a reordonat variantele de nume (aliasurile) la 13
    înregistrări fără să schimbe nimic; ordinea numelor și a listelor din detalii nu mai contează."""
    det = {k: (sorted(map(str, v)) if isinstance(v, list) else v) for k, v in (r.get("details") or {}).items()}
    return digest({"names": _norm_names(r.get("names")), "programme": r.get("programme") or "",
                   "date": r.get("date") or "", "details": det})


LIST_PUBLISH_MAX_DAYS = 30
# 11.12.2026: în canalul public doar știrile despre sancțiuni/dosare/restricții (config „canal_doar_sanctiuni”)
CANAL_DOAR_SANCTIUNI = True
# Steag, țară și denumirea listei, pentru textul narativ (se pot schimba din config: flag, country, authority, list_name)
LIST_META = {
    "eu": ("🇪🇺", "UE", "Consiliul UE", "lista consolidată a sancțiunilor financiare a UE", "lista de sancțiuni a UE"),
    "ofac": ("🇺🇸", "SUA", "Oficiul pentru Controlul Activelor Străine (OFAC) al Trezoreriei SUA", "lista SDN a OFAC",
             "lista SDN a OFAC"),
    "uk": ("🇬🇧", "Regatul Unit", "Guvernul Regatului Unit", "lista britanică de sancțiuni (UK Sanctions List)",
           "lista britanică de sancțiuni"),
    "canada": ("🇨🇦", "Canada", "Guvernul Canadei", "lista canadiană de sancțiuni (SEMA)", "lista canadiană de sancțiuni"),
}


def list_date(v):
    """Data desemnării din liste (2025-05-20, 20/05/2025, 20.05.2025) → date, sau None."""
    v = (v or "").strip()[:10]
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return dt.datetime.strptime(v, f).date()
        except ValueError:
            pass
    return None


def list_meta(src):
    flag, country, auth, lname, short = LIST_META.get(src["key"], ("📋", src["label"].split(" · ")[0], "", src["label"],
                                                                  src["label"]))
    lname = src.get("list_name", lname)
    return (src.get("flag", flag), src.get("country", country), src.get("authority", auth), lname,
            src.get("list_short", short if "list_name" not in src else lname))


def _clean_name(n):
    return re.sub(r"\s+", " ", n or "").strip()


def fmt_list_events(events, matcher):
    """Schimbările unei liste, grupate pe (tip, entitate): un bloc narativ pentru fiecare grup."""
    groups = {}
    for ev in events:
        kind, src, r, old = ev
        groups.setdefault((kind, tuple(r.get("persons", [])), bool(r.get("_neconfirmat"))), []).append(ev)
    return [fmt_list_event(g, matcher) for g in groups.values()]


LIST_DETAIL_LABEL = {"acte": "actele juridice", "nașteri": "data nașterii", "motivare": "motivarea",
                     "anexă": "anexa", "poziție": "poziția"}


def list_change(old, new):
    """Ce s-a schimbat la o înregistrare, în cuvinte simple (fără a copia textul listei)."""
    parts = []
    on, nn = set(_norm_names(old.get("names"))), set(_norm_names(new.get("names")))
    if nn - on:
        parts.append("s-a adăugat " + ("o variantă nouă a numelui" if len(nn - on) == 1 else "variante noi ale numelui")
                     + ": " + "; ".join(f"„{esc(x)}”" for x in sorted(nn - on)[:2]))
    if on - nn:
        parts.append("s-a scos " + ("o variantă a numelui" if len(on - nn) == 1 else "unele variante ale numelui"))
    if (old.get("programme") or "") != (new.get("programme") or ""):
        parts.append("s-a schimbat regimul de sancțiuni")
    if (old.get("date") or "") != (new.get("date") or ""):
        parts.append("s-a schimbat data desemnării")
    od, nd = old.get("details") or {}, new.get("details") or {}
    for k in sorted(set(od) | set(nd)):
        a, b = od.get(k), nd.get(k)
        if isinstance(a, list) and isinstance(b, list):
            a, b = sorted(map(str, a)), sorted(map(str, b))
        if a != b:
            parts.append(f"s-a actualizat {LIST_DETAIL_LABEL.get(k, k)}")
    return parts


def fmt_list_event(evs, matcher):
    """Un bloc scurt (07.12.2026, cerut de utilizatoare): iconiță, titlu, descriere scurtă, sursa cu hyperlink.
    Aliasurile, regimul, data desemnării etc. sunt pe site."""
    if isinstance(evs, tuple):
        evs = [evs]
    kind, src, r, _ = evs[0]
    flag, country, auth, lname, short = list_meta(src)
    who = ", ".join(matcher.name_of(n) for n in r.get("persons", []))
    names = [_clean_name(e[2]["names"][0]) for e in evs if e[2].get("names")]
    if who:
        whom = who
    elif len(names) == 1:
        whom = f"„{names[0]}”"
    else:
        whom = f"{len(evs)} entități noi"
    verb = {"ADĂUGARE": f"a inclus {whom} în {short}", "MODIFICARE": f"a actualizat datele despre {whom} în {short}",
            "ELIMINARE": f"a scos {whom} din {short}"}[kind]
    title = f"{flag} <b>{esc(country)} {esc(verb)}</b>"
    url = next((e[2].get("url") for e in evs if e[2].get("url")), "") or src.get("page_url", "")
    # 11.12.2026 (cerut de utilizatoare): ca în modelul „Monitor de securitate națională” — fără „Sursa:”,
    # hyperlinkul pe cuvintele care spun faptul, autoritatea numită în text
    def lk(words):
        return f'<a href="{esc(url)}">{esc(words)}</a>' if url else esc(words)
    authority = esc(auth or lname)
    if kind == "MODIFICARE":
        parts = []
        for e in evs:
            for x in list_change(e[3] or {}, e[2]):
                if x not in parts:
                    parts.append(x)
        desc = (f"În {lk('înregistrarea oficială')} " + esc(", ".join(parts[:3])) + ".") if parts else \
            f"{authority} a {lk('actualizat înregistrarea')}."
    elif kind == "ADĂUGARE":
        desc = (f"{authority} a anunțat {lk('o desemnare nouă') if len(evs) == 1 else lk(f'{len(evs)} desemnări noi')}") + (
            "." if who else (", legată de Republica Moldova; persoana nu este încă în registru."
                             if any(e[2].get("md") for e in evs)
                             else ", într-un regim urmărit pentru Republica Moldova; nu este încă în registru."))
    else:
        desc = (f"Înregistrarea {lk('nu mai figurează')} în lista publicată de {authority}." if len(evs) == 1
                else f"{len(evs)} înregistrări {lk('nu mai figurează')} în lista publicată de {authority}.")
    quiet = False
    if any(e[2].get("_neconfirmat") for e in evs):
        # potrivire doar după nume: lista nu are data nașterii, sau fișa nu o are; nu se publică până la verificare
        quiet = "identitate"
        pb = set()
        for n in r.get("persons", []):
            p = next((x for x in matcher.persons if x["n"] == n), None)
            pb |= person_births(p) if p else set()
        desc += (f"\n⚠️ <i>De verificat: potrivire doar după nume (în listă: n. {esc(_fmt_dobs(record_dobs(r)))}; "
                 f"în fișă: {esc(_fmt_dobs(pb))}). Nu s-a publicat în canal.</i>")
    # 11.12.2026: rândul pentru formatul „listă” (model RadarPolitic): steag, țara cu link, faptul bold
    line = f'{flag} {lk(country)} <b>{esc(verb)}</b>'
    return {"type": "list", "persons": r.get("persons", []), "text": f"{title}\n{desc}", "quiet": quiet, "line": line,
            "item": {"title": f"{src['label']}: {kind.lower()} ({'; '.join(names[:1])})",
                     "link": url, "outlet": src["label"], "names": names[:3],
                     "pub": dt.datetime.now(dt.timezone.utc).isoformat(), "primary": [url] if url else []}}


def parse_feed(data):
    root = strip_ns(ET.fromstring(data))
    items = []
    for it in list(root.iter("item")) + list(root.iter("entry")):
        def t(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        link = t("link")
        if not link:
            el = it.find("link")
            link = el.get("href", "") if el is not None else ""
        src_el = it.find("source")
        items.append({"title": html.unescape(t("title")),
                      "summary": re.sub(r"<[^>]+>", " ", html.unescape(t("description") or t("summary"))),
                      "link": link, "guid": t("guid") or t("id") or link,
                      "date": t("pubDate") or t("published") or t("updated"),
                      "outlet": (src_el.text or "").strip() if src_el is not None and src_el.text else ""})
    return items


# ───────────────────────── canale Telegram publice ─────────────────────────
# Canalele publice pot fi citite fără abonare prin previzualizarea web t.me/s/<canal> (ultimele ~20 de postări).
# Fiecare postare devine un „articol” ca în RSS și trece prin aceeași deduplicare (același eveniment o dată,
# și față de știrile din presă, și între RO/RU).

CONTURI = os.path.join(HERE, "site", "continut", "conturi.json")


def tg_handle(url):
    m = re.match(r"https?://(?:t\.me|telegram\.me)/(?:s/)?([A-Za-z0-9_]{4,})/?$", (url or "").strip())
    return m.group(1) if m else None


def tg_own_channels(persons):
    """Canalele proprii (confirmate sau probabile) ale persoanelor urmărite, din site/continut/conturi.json."""
    by_id = {p.get("id"): p["n"] for p in persons}
    out = []
    for pid, rec in (load_json(CONTURI, {}) or {}).items():
        if pid.startswith("_") or pid not in by_id:
            continue
        for c in rec.get("conturi", []):
            h = tg_handle(c.get("url"))
            if c.get("platforma") == "Telegram" and h and c.get("verificare") in ("confirmat", "probabil") \
                    and c.get("monitorizat", True) and c.get("stare") not in ("șters", "privat"):
                out.append({"ch": h, "owner": by_id[pid], "title": c.get("nume") or h})
    return out


def parse_tg(data, ch, title=""):
    """Postările din pagina publică t.me/s/<canal>: text, link permanent, ora."""
    s = data.decode("utf-8", errors="replace")
    m = re.search(r'<meta property="og:title" content="([^"]*)"', s)
    # 04.12: numele dat în config are prioritate (titlurile canalelor sunt adesea lungi sau pline de emoji)
    name = title or (onest_clean(html.unescape(m.group(1)), 40) if m else ch)
    items = []
    for block in s.split('data-post="')[1:]:
        post = block.split('"', 1)[0]
        if "/" not in post:
            continue
        t = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if not t:
            continue
        text = re.sub(r"<br\s*/?>", "\n", t.group(1))
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
        text = re.sub(r"[ \t]+", " ", text).strip()
        if len(text) < 20:
            continue
        d = re.search(r'<time[^>]*datetime="([^"]+)"', block)
        first = next((x.strip() for x in text.split("\n") if len(x.strip()) >= 15), text)
        # alte canale publice citate de postare (redirecționare, linkuri, @menționări): pentru descoperirea automată
        refs = set(re.findall(r'href="https?://t\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{4,31})(?:/\d+)?"', block))
        refs |= set(re.findall(r"(?<![\w.])@([A-Za-z][A-Za-z0-9_]{4,31})\b", text))
        items.append({"title": first[:180] + ("…" if len(first) > 180 else ""), "summary": text[:1500],
                      "link": "https://t.me/" + post, "guid": "tg:" + post, "date": d.group(1) if d else "",
                      "outlet": "Telegram · " + name, "tg": ch, "refs": sorted(refs)})
    return items


TG_SKIP = re.compile(r"(bot|^joinchat|^share|^addstickers|^iv|^proxy|^socks|^setlanguage|^addtheme|^contact)$|^(s|c|c/\d+)$", re.I)


# 05.12.2026: postările-rezumat („ГЛАВНОЕ НА УТРО”, „Principalul … pe scurt”) au multe știri diferite, câte una pe rând,
# marcate cu același simbol (🔹, •, ▪️). O astfel de postare NU e despre persoana numită într-un singur rând: păstrăm doar
# rândurile care numesc o persoană urmărită (sau, pe canalul propriu, cele despre sancțiuni), iar restul se ignoră.
# Altfel știrea despre decesul Liubei Babuțchi ajungea atribuită Evgheniei Guțul, numită doar în primul rând.
DIGEST_HEAD = re.compile(r"главное|главные новости|итоги дня|коротко|кратко|дайджест|principal(ul|ele)|pe scurt|rezumat|"
                         r"știrile zilei|stirile zilei|digest", re.I)


def _bullet(line):
    m = re.match(r"\s*([^\w\s«„\"'(\[]{1,4})\s*(?=\w|[«„\"'])", line)
    return m.group(1).replace("\ufe0f", "") if m else ""


def digest_lines(text):
    """Rândurile-știre ale unei postări-rezumat, sau [] dacă postarea nu e un rezumat.
    Rezumat = cel puțin 3 rânduri care încep cu același simbol (ori 3+ rânduri cu simbol și un antet de tip „Главное”)."""
    lines = [x.strip() for x in (text or "").split("\n") if len(x.strip()) >= 15]
    marks = [(_bullet(x), x) for x in lines]
    bul = [(b, x) for b, x in marks if b]
    if len(bul) < 3:
        return []
    top = max({b for b, _ in bul}, key=lambda b: sum(1 for c, _ in bul if c == b))
    same = [x for b, x in bul if b == top]
    head = " ".join(lines[:2])
    if len(same) >= 3 and (len(same) >= 4 or DIGEST_HEAD.search(head)):
        # rândurile lungi (paragrafe) nu fac un rezumat: o postare obișnuită cu 3 paragrafe marcate rămâne întreagă
        if sum(len(x) for x in same) / len(same) <= 260:
            return [re.sub(r"^\s*[^\w\s«„\"'(\[]{1,4}\s*", "", x) for x in same]
    return []


def digest_focus(it, matcher, owner=None, keywords=None):
    """Postare-rezumat: titlul și textul devin doar rândurile relevante (o persoană urmărită o numește;
    pe canalul propriu: rândurile despre sancțiuni). Întoarce True dacă postarea era un rezumat."""
    parts = digest_lines(it.get("summary") or "")
    if not parts:
        return False
    keep = [x for x in parts if matcher.in_text(x)]
    if owner:
        keep += [x for x in parts if x not in keep and sanctions_related(x, keywords)]
    it["digest"] = len(parts)
    it["digest_all"], it["digest_title"] = it.get("summary", ""), it.get("title", "")
    if keep:
        it["title"] = keep[0][:180] + ("…" if len(keep[0]) > 180 else "")
        it["summary"] = "\n".join(keep[:3])
    else:
        it["title"], it["summary"] = parts[0][:180], ""  # nimic relevant: nu va fi reținută
        it["digest_irelevant"] = True
    return True


def tg_discover(state, items, known):
    """Adaugă în rezervă canalele citate de postări (fără cele deja urmărite)."""
    pool = state.setdefault("tg_pool", {})
    for it in items:
        for h in it.get("refs", []):
            k = h.lower()
            if k in known or TG_SKIP.search(k):
                continue
            e = pool.setdefault(k, {"ch": h, "refs": 0, "crawls": 0, "hits": 0, "fail": 0, "last": ""})
            e["refs"] += 1
    if len(pool) > 3000:  # păstrează cele mai promițătoare
        keep = sorted(pool.items(), key=lambda kv: (-kv[1]["hits"], -kv[1]["refs"]))[:2500]
        state["tg_pool"] = dict(keep)


def tg_pick(state, budget, now=None):
    """Canalele descoperite citite la această rulare: întâi cele care au mai adus știri, apoi cele citate des;
    canalele fără nicio știre după 5 citiri sunt recitite doar o dată pe săptămână, cele care nu răspund (3 ori) ies."""
    now = now or dt.datetime.now(dt.timezone.utc)
    week = (now - dt.timedelta(days=7)).isoformat()
    ok = [e for e in state.get("tg_pool", {}).values()
          if e["fail"] < 3 and not (e["hits"] == 0 and e["crawls"] >= 5 and e["last"] > week)]
    ok.sort(key=lambda e: (-e["hits"], e["last"] != "", -e["refs"], e["last"]))
    return ok[:budget]


def parse_date(v):
    if not v:
        return None
    try:
        d = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = email.utils.parsedate_to_datetime(v)
        except Exception:  # noqa: BLE001
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def feed_urls(src, persons, state=None):
    if src.get("type") == "telegram":
        by_id = {p.get("id"): p["n"] for p in persons}
        chans = [dict(c, owner=by_id.get(c.get("owner"))) for c in src.get("channels", [])]
        if src.get("own_channels", True):
            chans = tg_own_channels(persons) + chans
        if state is not None and src.get("discover", True):
            known = {c["ch"].lower() for c in chans} | {x.lower() for x in src.get("respinse", [])}
            chans += [{"ch": e["ch"], "owner": None, "found": True}
                      for e in tg_pick(state, src.get("discover_per_run", 40)) if e["ch"].lower() not in known]
        seen = set()
        for c in chans:
            if c["ch"].lower() not in seen:
                seen.add(c["ch"].lower())
                yield c, c.get("url") or "https://t.me/s/" + c["ch"]
    elif src.get("per_person"):
        for p in persons:
            # „cautare”: termenii pentru Google News când variantele nu sunt potrivite (organizațiile: formele declinate)
            q = " OR ".join(f'"{v}"' for v in (p.get("cautare") or p["variants"][:3] + p.get("surnames", [])[:3]))
            yield p["n"], src["url"].format(q=urllib.parse.quote(q))
    else:
        yield None, src["url"]


# ───────────────────────── traducere în română ─────────────────────────
# Limba de postare: doar română. Titlurile în rusă/engleză sunt traduse automat: întâi gratuit (Google Translate,
# fără cheie), iar dacă nu merge, cu Claude Haiku (secretul ANTHROPIC_API_KEY; câțiva cenți pe lună). Traducerile
# se țin minte în stare, ca același titlu să nu fie tradus de două ori.
RO_MARKERS = re.compile(r"[ăâîșțşţ]|\b(și|si|de|la|în|in|cu|pe|din|pentru|despre|că|nu|este|a fost)\b", re.I)
TR_PER_RUN = 60
TR_MAX_CYR = 12  # încercări pentru un titlu din dosar în chirilică (~3 zile de rulări), apoi renunță
_TR_COUNT = [0]


def needs_ro(text):
    t = clean_title(text or "")
    if not re.search(r"[A-Za-zА-Яа-яЁё]", t):
        return False
    return is_cyrillic(t) or not RO_MARKERS.search(t)


def _tr_google(text):
    q = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": "ro", "dt": "t", "q": text})
    data = json.loads(fetch("https://translate.googleapis.com/translate_a/single?" + q, timeout=20, retries=2))
    return "".join(seg[0] for seg in data[0] if seg and seg[0]).strip(), (data[2] if len(data) > 2 else "")


def _tr_claude(text):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return ""
    # Haiku 5.5 gândește implicit, iar gândirea consumă din max_tokens: efort mic și loc suficient,
    # altfel traducerea iese tăiată la jumătate (ex. „Stoianoglo” în loc de tot titlul).
    body = json.dumps({"model": "claude-haiku-5-5", "max_tokens": 2000, "output_config": {"effort": "low"},
                       "messages": [{"role": "user", "content":
                       "Tradu în limba română titlul de mai jos. Răspunde doar cu traducerea, fără ghilimele "
                       "suplimentare și fără explicații. Numele proprii se scriu în grafia românească "
                       "(ex. Шор → Șor, Фуртунэ → Furtună).\n\n" + text}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        out = json.load(r)
    if out.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
        return ""  # răspuns tăiat (max_tokens) sau refuzat: nu păstrăm o traducere incompletă
    return "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text").strip()


def _unclosed(s):
    return s.count("(") > s.count(")") or s.count("„") + s.count("«") > s.count("”") + s.count("»")


def looks_cut(ro, orig):
    """Traducere vizibil incompletă: mult mai scurtă decât originalul sau cu o paranteză/ghilimea deschisă
    care în original e închisă (ex. „Maryland Eastern Shore Hawks (”)."""
    raw = (orig or "").strip()  # clean_title scurtează uneori mult titlul (taie după „ – ”)
    ro, orig = (ro or "").strip(), clean_title(orig or "")
    if not ro:
        return False
    if len(orig) >= 30 and len(ro) < 0.4 * len(orig):
        return True
    # 04.12.2026: Haiku a întors o dată și raționamentul („Wait, let me translate carefully…”) în loc de titlu
    if "\n" in ro or len(ro) > 4 * max(len(orig), len(raw)) + 80 or re.search(r"\b(let me|translat|wait,)", ro, re.I):
        return True
    return _unclosed(ro) and not _unclosed(orig.replace('"', "”"))


def to_ro(state, text):
    """Traducerea în română a unui titlu (sau "" dacă nu e nevoie ori nu s-a putut)."""
    if not needs_ro(text) or os.environ.get("MONITOR_NO_TRANSLATE"):
        return ""
    cache = state.setdefault("tr_cache", {})
    k = hashlib.sha1(text.encode()).hexdigest()[:16]
    if k in cache:
        if not looks_cut(cache[k], text):
            return cache[k]
        del cache[k]  # traducere tăiată păstrată de o rulare mai veche: o refacem
    if _TR_COUNT[0] >= TR_PER_RUN:
        return ""
    _TR_COUNT[0] += 1
    ro = ""
    try:
        ro, lang = _tr_google(text)
        if lang == "ro":
            ro = ""
    except Exception:  # noqa: BLE001
        try:
            ro = _tr_claude(text)
        except Exception:  # noqa: BLE001
            ro = ""
    if ro and ro.strip().lower() != text.strip().lower() and not looks_cut(ro, text):
        ro = fix_names(ro)
        cache[k] = ro
        if len(cache) > 4000:
            for old in list(cache)[:1000]:
                del cache[old]
        return ro
    return ""


def translate_item(state, it):
    """Titlul știrii devine românesc; originalul rămâne în title_orig (și în dosar, la „titlu_original”)."""
    orig = it["title"]
    ro = to_ro(state, clean_title(orig))
    if ro:
        it["outlet"] = it.get("outlet") or source_outlet(orig)
        it["title_orig"], it["title"], it["translated"] = orig, ro, True


RUN_RECS = set()  # știrile reținute în rularea curentă (id-ul obiectului)


def run_rss(src, matcher, state):
    key = "rss:" + src["key"]
    seen = state.setdefault(key, {"init": False, "ids": []})
    seen_set = set(seen["ids"])
    max_age = dt.timedelta(days=src.get("max_age_days", 7))
    now = dt.datetime.now(dt.timezone.utc)
    events, new_ids, errors, dups = [], [], [], 0
    streak = seen.setdefault("feed_errors", {})  # flux → câte rulări la rând a eșuat
    tg = src.get("type") == "telegram"
    known = set()
    if tg:
        known = ({c["ch"].lower() for c in src.get("channels", [])} | {c["ch"].lower() for c in tg_own_channels(matcher.persons)}
                 | {x.lower() for x in src.get("respinse", [])})  # canalele respinse din canalul de ciorne nu mai sunt propuse
    found_n = 0
    fixed_ok = False  # cel puțin un canal urmărit (nu descoperit) a răspuns la rularea asta
    for pn, url in feed_urls(src, matcher.persons, state if tg else None):
        pool_e = state.get("tg_pool", {}).get(pn["ch"].lower()) if tg and pn.get("found") else None
        try:
            items = parse_tg(fetch(url, timeout=30, retries=1 if pool_e else 3), pn["ch"], pn.get("title", "")) if tg else parse_feed(fetch(url))
            if not pool_e:
                streak.pop(url, None)
                fixed_ok = True
        except Exception as e:  # noqa: BLE001
            if pool_e is not None:  # un canal descoperit care nu răspunde nu e eroare a sursei
                # dacă nici canalele urmărite n-au răspuns, a căzut t.me (nu canalul): nu-l penalizăm,
                # altfel o pană de câteva ore a Telegramului ar scoate definitiv toate canalele descoperite
                pool_e["fail"] += 1 if fixed_ok else 0
                pool_e["last"] = now.isoformat()
                continue
            errors.append(str(e)[:120])
            streak[url] = streak.get(url, 0) + 1
            continue
        if tg:
            tg_discover(state, items, known)
            if pool_e is not None:
                found_n += 1
                pool_e["crawls"] += 1
                pool_e["last"] = now.isoformat()
                pool_e["fail"] = 0 if items else pool_e["fail"] + 1  # fără previzualizare publică: canal privat sau blocat
        for it in sorted(items, key=lambda x: is_cyrillic(x["title"])):
            if not it["outlet"] and src.get("outlet"):
                it["outlet"] = src["outlet"]  # flux direct al unei publicații: numele ei, pentru „relatează X”
            iid = hashlib.sha1((it["guid"] or it["title"]).encode()).hexdigest()[:16]
            if iid in seen_set or iid in new_ids:
                continue
            new_ids.append(iid)
            if not seen["init"]:
                continue
            pub = parse_date(it["date"])
            if pub and now - pub > max_age:
                continue
            if tg:
                digest_focus(it, matcher, pn.get("owner"), src.get("keywords"))
            blob = it["title"] + " " + it["summary"]
            hits = matcher.in_text(blob)
            if (not hits and not tg and src.get("per_person") and pn is not None and matcher.md_context(blob)
                    and tg_sanctions_related(blob, None, [])):  # 16.12: doar cuvinte de sancțiuni (nu „interdicție de intrare”, „proces”)
                # 08.12.2026: Google News a găsit articolul după numele persoanei (căutare exactă, în textul articolului),
                # dar titlul nu o numește („Două moldovence… sancționate de SUA”): contează doar dacă e despre
                # Moldova și despre sancțiuni/dosare
                hits = [pn]
                it["prin_cautare"] = True
            if it.get("digest_irelevant"):
                hits = []
                if pn.get("owner"):
                    # rezumat de pe canalul propriu fără niciun rând relevant: rămâne întreg, doar în dosar
                    it["title"], it["summary"] = it.pop("digest_title"), it["digest_all"]
                    blob = it["title"] + " " + it["summary"]
            named = [n for n in hits if n not in matcher.doar_dosar]  # numite în text (fără canalul propriu)
            sr = ((lambda extra=None: tg_sanctions_related(blob, extra, named)) if tg
                  else (lambda extra=None: sanctions_related(blob)))
            threats = national_threats(blob) if tg else []  # 03.12: eticheta 🛡 doar pe postările Telegram, nu pe presă
            if threats:
                it["sna"] = threats
            kw_hit = ((sr(src.get("keywords")) or bool(threats)) if tg
                      else any(norm(k) in norm(blob) for k in src.get("keywords", [])))
            observe_candidates(state, it, hits, matcher, pub)
            quiet = False
            if tg and pn.get("owner") and it.get("digest_irelevant"):
                hits, quiet = [pn["owner"]], True
            elif tg and pn.get("owner"):
                # canalul propriu al unei persoane urmărite: postarea intră în dosarul ei (Presă pe profil);
                # în canalul de alerte apare doar dacă e despre sancțiuni/dosare sau numește altă persoană urmărită
                # în canalul de alerte apare DOAR dacă e despre sancțiuni, dosare, procese sau restricții
                # (chiar dacă numește și altă persoană urmărită); restul rămâne doar în dosar
                hits = sorted(set(hits) | {pn["owner"]}, key=nkey)
                quiet = not kw_hit
            elif not hits and not kw_hit and not src.get("publish_all"):
                continue
            elif tg and not hits:
                continue  # canal de știri: doar postările care numesc o persoană urmărită
            elif tg and not kw_hit:
                quiet = True  # despre o persoană urmărită, dar fără legătură cu sancțiunile: doar în dosar
            elif pool_e is not None:
                # canal descoperit automat, neaprobat: nu ajunge în canalul public, doar în dosar și în canalul de ciorne
                quiet = "descoperit"
            if (not quiet and hits and not (tg and pn.get("owner")) and all(n in matcher.doar_dosar for n in hits)
                    and not sr()):
                # 04.12: entitate monitorizată doar pentru legături (ex. Adunarea Populară a Găgăuziei): activitatea ei
                # obișnuită rămâne în dosar; în canal doar știrile despre sancțiuni/dosare sau cu o persoană din registru
                quiet = True
            if (not quiet and hits and CANAL_DOAR_SANCTIUNI and not src.get("publish_all")
                    and not (sr(src.get("keywords")) if tg else sanctions_related(blob))):
                # 11.12.2026 (cerut de utilizatoare, după știrea despre învestirea bașcanului): în canal DOAR știrile
                # despre sancțiuni, dosare, procese, restricții; restul (inclusiv „interes național”) doar în dosare
                quiet = True
            translate_item(state, it)
            if tg and pn.get("owner"):
                it["tg_owner"] = pn["owner"]
            dup = find_duplicate(state, it, pub, hits=hits)
            if dup is not None:  # același eveniment deja reținut (altă publicație sau altă limbă): nu se repetă
                outlet = it["outlet"] or source_outlet(it["title"])
                if dup.get("translated") and not it.get("translated") and id(dup) in RUN_RECS and not dup.get("ro_alt"):
                    # știrea reținută acum e o traducere, iar aceasta e originalul românesc: se publică varianta RO
                    dup["ro_alt"] = {"title": it["title"], "link": it.get("link", ""), "outlet": outlet}
                if outlet and quiet != "descoperit" and outlet not in dup.setdefault("also", []) and outlet != dup.get("outlet"):
                    dup["also"].append(outlet)
                    dup.setdefault("also_links", []).append({"outlet": outlet, "link": it.get("link", "")})
                dups += 1
                continue
            if pool_e is not None:
                pool_e["hits"] += 1
            rec = remember_news(state, it, hits, pub)
            RUN_RECS.add(id(rec))
            events.append({"type": "news", "persons": hits, "src": src["label"], "rec": rec, "quiet": quiet,
                           "item": {**it, "pub": pub.isoformat() if pub else ""}})
    first = not seen["init"]
    seen["ids"] = (seen["ids"] + new_ids)[-src.get("keep_ids", 20000):]
    seen["init"] = True
    note = f"{len(new_ids)} {'postări' if tg else 'articole'} noi văzute, {len(events)} relevante, {dups} repetate omise"
    if tg and src.get("discover", True):
        note += f"; canale descoperite: {len(state.get('tg_pool', {}))} în rezervă, {found_n} citite acum"
    if tg and any(e.get("quiet") for e in events):
        note += f" ({sum(1 for e in events if e.get('quiet'))} din canale proprii doar în dosare)"
    if first:
        note += " (instantaneu inițial, nimic publicat)"
    if errors:
        note += f"; {len(errors)} fluxuri cu eroare"
    return events, note


# Postare Telegram „despre sancțiuni”: cuvinte care încep cu una dintre aceste rădăcini (fără diacritice,
# litere mici). Un spațiu la final = cuvântul exact (ex. „суд ” nu prinde „судьба”, „ес ” nu prinde „интерес”).
SANCTION_STEMS = [
    # sancțiuni, restricții
    "sanctiun", "sanction", "sanctionat", "restrictiv", "restrictii impuse", "restrictiile impuse",
    "restrictii individuale", "restrictiile de activitate", "restrictii de activitate", "masuri restrictive", "lista neagra", "embargo", "ofac",
    "inghetarea activ", "inghetarea bunuri", "active inghetat", "bunuri inghetat", "blocarea activ", "blocarea bunuri",
    "blocarea conturi", "active blocate", "bunuri blocate", "conturi blocate", "confisc", "sechest", "interdictie de",
    "interzis intrarea",
    # 03.12: fără „blocare/blocat” (drumuri, site-uri) și „заблокир/блокировк” (дорогу): doar active, bunuri, conturi
    "санкц", "санкцион", "ограничительн", "черн список", "черный список", "заморожен", "блокировка счет",
    "блокировка актив", "заблокированы счет", "заблокированы актив", "конфиск", "арестован", "запрет на въезд",
    # dosare, procese, justiție
    # 03.12: „procesul ” prindea „procesul de integrare”, „penal” prindea „penalizare”, „instant” prindea „instantaneu”
    "dosar", "proces penal", "procesul penal", "procesul lui", "procesului penal", "urmarir", "penal ", "penala", "penale",
    "condamn", "sentint", "instanta ", "instantei", "instantele", "instantelor", "instante ",
    "judecat", "judecator", "tribunal", "curtea de apel", "curtea suprema", "curtea constitutional", "cedo",
    "strasbourg", "procuror", "procuratur", "anticoruptie", "cna ", "inculpat", "invinuit", "acuzat de",
    "acuzati de", "arest", "retinut", "retinere", "perchezit", "extrad", "interpol", "mandat de arest",
    # 03.12: „дело” singur înseamnă și „chestiune” („в чем дело”), „задерж” prindea „задержка” (întârziere)
    "уголовн", "по делу", "дело о", "дело против", "делу о", "деле о", "о деле", "в деле", "материалы дела", "возбудил дело",
    "возбуждено дело", "суд ", "суда ", "суде ", "судом ", "суду ", "судебн", "судья",
    "судьи", "приговор", "осужд", "осуди", "прокурор", "прокуратур", "антикорруп", "нац ", "обвиняем",
    "обвинительн", "арест", "задержан", "задержал", "задержат", "обыск", "экстрад", "интерпол", "еспч", "страсбург", "розыск",
    # decizii ale UE
    "ue a ", "uniunea europeana a", "consiliul ue", "евросоюз ввел", "ес ввел",
]


def sanctions_related(text, extra=None):
    """Postarea vorbește despre regimul de sancțiuni (sancțiuni, restricții, dosare, procese, judecată)?"""
    t = " " + norm(text) + " "
    if t.startswith((" дело ", " дела ")):  # titlu care începe cu „Дело …” = un dosar („Дело «Чёрный кулёк»”)
        return True
    stems = SANCTION_STEMS + [norm(k) + (" " if k.endswith(" ") else "") for k in (extra or [])]
    return any(" " + st in t for st in stems if st.strip())


# 16.12.2026 (cerut de utilizatoare): postările Telegram despre alte dosare/anchete (ex. fraudă crypto în Franța, atribuțiile SIS,
# începutul activității unei adunări) treceau doar fiindcă textul conținea „procuror”, „percheziții”, „CNA”, „dosar”.
# Pentru Telegram: cuvintele de sancțiuni propriu-zise (CORE) trec singure; cele judiciare trec doar dacă postarea
# NUMEȘTE în text o persoană/organizație urmărită (nu doar canalul ei propriu, nu entitățile „doar_dosar”);
# cele vagi (WEAK: „CNA”, „UE a …”, „нац”) nu mai contează deloc.
_SC_END = SANCTION_STEMS.index("dosar")
SANCTION_WEAK = {"cna ", "нац ", "ue a ", "uniunea europeana a", "consiliul ue", "евросоюз ввел", "ес ввел"}
SANCTION_CORE = [x for x in SANCTION_STEMS[:_SC_END]
                 if x not in ("confisc", "sechest", "interdictie de", "конфиск", "арестован")]
SANCTION_JUDICIAL = [x for x in SANCTION_STEMS if x not in SANCTION_CORE and x not in SANCTION_WEAK]


def tg_sanctions_related(text, extra=None, named=()):
    """Variantă strictă pentru postările Telegram: vezi comentariul de mai sus."""
    t = " " + norm(text) + " "
    stems = SANCTION_CORE + [norm(k) + (" " if k.endswith(" ") else "") for k in (extra or [])]
    if any(" " + st in t for st in stems if st.strip()):
        return True
    if not named:
        return False
    if t.startswith((" дело ", " дела ")):
        return True
    return any(" " + st in t for st in SANCTION_JUDICIAL if st.strip())


# Comportament care subminează interesul național al RM / promovează interesul Federației Ruse.
# Reper: Strategia națională de apărare (Hotărârea Parlamentului nr. 319/2024, legis.md doc_id=146655),
# care numește Federația Rusă principala sursă de amenințări (război hibrid, dezinformare, ingerință electorală,
# separatism, șantaj energetic, subminarea statalității și a parcursului european). Categoria → rădăcini de cuvinte
# (fără diacritice, litere mici; un spațiu la final = cuvântul exact).
NATIONAL_THREATS = {
    "aliniere la Rusia": ("kremlin", "putin", "moscov", "pro rus", "prorus", "русский мир", "lumea rusa", "uniunea eurasiat",
                          "eurasiat", "евразийск", "еаэс", "csi ", "снг ", "кремл", "путин", "пророссийск", "союз с росси",
                          "partener strategic rusia", "дружба с россией", "сближение с россией", "rusia ", "россия ", "росси"),
    "statalitate și identitate": ("statalitat", "государственност", "suveranit", "суверенит", "limba moldoveneasca",
                                  "молдавский язык", "молдавского языка", "istoria moldovei", "история молдовы", "unionis",
                                  "унионис", "румыниз", "romaniz", "moldovenism", "молдовенизм", "anexare", "аннекс"),
    "neutralitate, NATO, UE": ("neutralit", "нейтралитет", "nato", "нато", "antieuropean", "антиевропейск",
                               "евроинтеграц", "integrarea europeana", "aderarea la ue", "вступление в ес",
                               "референдум", "referendum"),
    "separatism și autonomii": ("separat", "сепарат", "federaliz", "федерализ", "autonomi", "автоном", "gagauz", "гагауз",
                                "transnistr", "приднестров", "pmr ", "пмр ", "tiraspol", "тираспол", "comrat", "комрат"),
    "destabilizare, delegitimarea instituțiilor": (
        "protest", "протест", "miting", "митинг", "rasturn", "сверг", "свержен", "revolut", "революц", "maidan", "майдан",
        "nesupunere", "неповинов", "boicot", "бойкот", "dictatur", "диктатур", "regimul sandu", "режим санду",
        "режима санду", "uzurp", "узурп", "justitia capturata", "justitie capturata", "захват власти", "capturarea statului",
        "repres", "репресс", "prizonier politic", "политзаключ", "политическ преследован", "persecuti", "преследован"),
    "ingerință electorală, finanțare ilicită": (
        "cumparare de voturi", "cumpararea voturi", "corupere electoral", "coruperea aleg", "подкуп", "финансирован",
        "finantare ilicit", "finantarea ilegal", "bani din rusia", "деньги из росси", "promsvyaz", "промсвязь",
        "schema de finantare", "схема финансирован", "vot platit"),
    "șantaj energetic": ("gazprom", "газпром", "gaz rusesc", "российский газ", "российского газа", "moldovagaz",
                         "молдовагаз", "criza energetic", "энергетическ кризис", "tranzitul gaz"),
    "asociere cu motivul sancțiunii": (  # partidele, blocurile și organizațiile pentru care au fost sancționați
        "blocul victorie", "blocului victorie", "partidul victorie", "partidului victorie", "blocul pobeda",
        "блок победа", "блока победа", "блоке победа", "партия победа", "партии победа", "политический блок победа",
        "partidul sor", "partidului sor", "partidul politic sor", "партия шор", "партии шор", "moldova mare",
        "великая молдова", "великой молдовы", "великую молдову", "partidul sansa", "partidului sansa", "партия шанс",
        "партии шанс", "renastere", "партия возрождение", "партии возрождение", "evrazia", "евразия", "евразии",
        "fasm", "forta alternativa", "сила альтернативы", "garda tinara"),
    "guvernare și parcurs european": (  # critici ale subiecților la adresa guvernării și a integrării europene
        "sandu ", "sandu,", "sandu.", "maia sandu", "санду", "grosu", "гросу", "recean", "речан", "munteanu", "мунтяну",
        "guvernar", "guvernul", "guvernului", "puterea de la chisinau", "правительств", "власти", "властей", "власть ",
        "regimul pas", "partidul pas", "pas ul", "партия пас", "партии пас", "партия действия", "parcursul european",
        "integrarea european", "aderare", "евроинтеграц", "евросоюз", "bruxelles", "брюссел", "eurocrat", "еврочиновн"),
    "propuneri și solicitări tendențioase": (
        "propun", "solicit", "cere ", "cerem", "предлага", "предложи", "предложени", "требу", "призыва", "призвал",
        "initiativ", "инициатив", "proiect de lege", "законопроект", "sarbatoare national", "национальным праздником"),
    "narative de război": ("svo ", "сво ", "специальн военн", "operatiunea special", "nazist", "нацист", "денацификац",
                           "киевский режим", "regimul de la kiev", "войне на украин", "бандеров"),
}


# o propunere/solicitare contează doar dacă privește statul: legi, instituții, școală, sărbători, limbă, alegeri etc.
PROPOSAL_TARGETS = ("lege", "legi ", "закон", "parlament", "парламент", "scoal", "школ", "sarbator", "праздник",
                    "referendum", "референдум", "constituti", "конституц", "limba", "язык", "statut", "статус",
                    "guvern", "правительств", "президент", "presedint", "alegeri", "выбор", "demisi", "отставк",
                    "abrog", "отмен", "interzic", "запрет", "istori", "истори", "national", "национальн")


# felicitări, zile de naștere, sărbători: păstrează doar „asociere cu motivul sancțiunii” (partidul/blocul sancționat)
GREETINGS = ("zi de nastere", "ziua de nastere", "zilei de nastere", "la multi ani", "felicit", "aniversar",
             "с днем рождения", "днем рождения", "день рождения", "поздравл", "юбиле", "craciun fericit",
             "paste fericit", "sarbatori fericite", "с рождеством", "с пасхой", "с праздником")
# categorii prea generale ca un singur cuvânt să ajungă (ex. „власти” din „удержаться у власти”): cer 2 rădăcini diferite
NEED_TWO = {"guvernare și parcurs european"}


def national_threats(text):
    """De ce contează textul: categoriile din Strategia națională de apărare, asocierea cu motivul sancțiunii,
    critica guvernării și a parcursului european (categoria „guvernare și parcurs european”), propunerile tendențioase (gol = niciuna)."""
    t = " " + norm(text) + " "
    greeting = any(" " + norm(g) in t for g in GREETINGS) and not sanctions_related(text)
    found = []
    for c, stems in NATIONAL_THREATS.items():
        hit = {norm(st) for st in stems if " " + norm(st) + (" " if st.endswith(" ") else "") in t}
        if len(hit) >= (2 if c in NEED_TWO else 1):
            found.append(c)
    if greeting:  # o felicitare contează doar dacă numește partidul/blocul sancționat (decis de utilizatoare, 03.12)
        found = [c for c in found if c == "asociere cu motivul sancțiunii"]
    if "propuneri și solicitări tendențioase" in found and not any(" " + norm(w) in t for w in PROPOSAL_TARGETS):
        found.remove("propuneri și solicitări tendențioase")
    return found


def is_cyrillic(text):
    letters = [ch for ch in text or "" if ch.isalpha()]
    return sum("а" <= ch.lower() <= "я" or ch.lower() == "ё" for ch in letters) > len(letters) / 2


# iconița fiecărei știri, după subiect (prima regulă potrivită); rădăcini în română și rusă, fără diacritice
NEWS_ICONS = [
    ("🇬🇧", ("marea britanie", "regatul unit", "londra", "britan", "великобритан", "британ", "лондон")),
    ("🇺🇸", ("sua", "statele unite", "washington", "ofac", "departamentul de stat", "сша", "вашингтон", "минфин сша")),
    ("🇪🇺", ("uniunea europeana", "consiliul ue", "ue ", " ue", "bruxelles", "cjue", "евросоюз", " ес ", "брюссел")),
    ("🇨🇦", ("canada", "канад")),
    ("🇨🇭", ("elvetia", "elvetian", "швейцар")),
    ("🇺🇦", ("ucraina", "ucrainean", "украин")),
    ("🇷🇺", ("rusia", "moscova", "kremlin", "росси", "москв", "кремл")),
    ("🚫", ("sanctiun", "санкци")),
    ("🚔", ("retinut", "arestat", "arest", "perchezit", "задержа", "арест", "обыск")),
    ("✈️", ("extrad", "экстрад")),
    ("⚖️", ("condamn", "sentint", "instant", "audiat", "допрос", "judecat", "curtea", "proces", "dosar", "procuror", "суд", "приговор",
            "осужд", "дело", "прокурор")),
    ("📖", ("cartea", "carte", "carti", "книг")),
    ("🗳", ("alegeri", "scrutin", "vot ", "partid", "bascan", "выбор", "партии", "партия", "башкан")),
    ("💰", ("bani", "milioane", "miliard", "avere", "bunuri", "confisc", "frauda", "деньг", "миллион", "имуществ")),
    ("🔍", ("investigat", "ancheta", "расследован")),
    ("🌐", ("site", "telegram", "tiktok", "facebook", "retele sociale", "канал", "соцсет")),
    ("🎥", ("(video)", "video", "interviu", "интервью")),
    ("🗣", ("declarat", "a spus", "afirma", "заявил", "заявила")),
]


def news_icon(title):
    t = " " + norm(clean_title(title)).replace("(", " (") + " "
    for icon, keys in NEWS_ICONS:
        if any(k in t for k in keys):
            return icon
    return "👤"


def short_title(title, limit=None):
    t = clean_title(title)
    if limit and len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:–-") + "…"
    return t


def fmt_tg_line(ev, matcher, title_max=None, with_desc=True):
    """Postare Telegram în secțiunea „Din canale Telegram”: iconiță, titlu, descriere scurtă, sursa cu hyperlink."""
    it = ev["item"]
    tmax = min(title_max or 140, 140)  # postările Telegram n-au titlu: primele rânduri, scurtate
    desc = (esc(end_dot(it["onest_desc"])) + " ") if with_desc and it.get("onest_desc") else ""
    return f"{news_icon(it['title'])} <b>{esc(onest_title(it, tmax))}</b>\n{desc}{news_source(ev, matcher)}"


def end_dot(t):
    t = (t or "").strip()
    return t if not t or t[-1] in ".!?…" else t + "."


def onest_title(it, limit=None):
    """Titlul de afișat: cel rescris „Onest Light” sau, în lipsă, titlul sursei curățat de emoji/unicode bold."""
    t = it.get("onest_title") or onest_clean(clean_title(it.get("title", "")))
    if limit and len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:–-") + "…"
    return t


def sna_tag(it):
    """Marcaj pentru știrile/postările care ating una dintre categoriile din NATIONAL_THREATS."""
    return f"\n🛡 <i>De ce contează: {esc(', '.join(it['sna'][:3]))}</i>" if it.get("sna") else ""


def post_relevant(text):
    """Postare Telegram care merită publicată: despre sancțiuni/dosare sau într-una din categoriile de mai sus."""
    return sanctions_related(text) or bool(national_threats(text))


def news_source(ev, matcher):
    """„Sursa: <link>” — singura informație despre sursă din canal (07.12.2026, cerut de utilizatoare)."""
    it = ev["item"]
    url = it.get("article") or it["link"]
    outlet = (it.get("outlet") or source_outlet(it["title"]) or domain(url)).replace("Telegram · ", "")
    if it.get("tg_owner") and matcher:
        return f'Sursa: <a href="{esc(url)}">{esc(matcher.name_of(it["tg_owner"]))}</a> (canalul propriu de Telegram).'
    return f'Sursa: <a href="{esc(url)}">{esc(outlet)}</a>' + sm_tag(outlet, url) + "."


def fmt_news(ev, matcher, title_max=None, with_desc=True):
    """O știre = iconiță, titlu scurt bold, descriere scurtă, sursa cu hyperlink. Restul (alte publicații, sursa
    primară, persoane, ora, marcaje) e pe site — cerut de utilizatoare 07.12.2026."""
    it = ev["item"]
    unv = " <i>(neverificat)</i>" if it.get("tg") else ""  # postările Telegram nu sunt verificate editorial
    desc = (esc(end_dot(it["onest_desc"])) + " ") if with_desc and it.get("onest_desc") else ""
    return f"{news_icon(it['title'])} <b>{esc(onest_title(it, title_max))}</b>{unv}\n{desc}{news_source(ev, matcher)}"


# ───────────────────────── stil „Onest Light” și verificarea sursei ─────────────────────────
# 04.12.2026 (utilizatoarea): în canalul principal fiecare noutate are titlu rescris neutru și o descriere
# narativă scurtă; nu se preia stilul canalului-sursă (litere „bold” unicode, emoji în șir, MAJUSCULE).
# Dacă pagina sursei nu răspunde, se caută o altă publicație care a scris același lucru; dacă nu există, nu se publică.

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF⬀-⯿️‍⃣]")


def onest_clean(text, limit=None):
    """Text sobru: litere „bold/italic” unicode → litere obișnuite, fără emoji, hashtaguri și MAJUSCULE."""
    t = unicodedata.normalize("NFKC", text or "")
    t = _EMOJI.sub(" ", t)
    t = "".join(ch for ch in t if unicodedata.category(ch) not in ("So", "Sk", "Co", "Cs", "Cf"))
    t = re.sub(r"(?<!\w)#\w+", " ", t)
    t = re.sub(r"[{}]", "", t)  # 11.12.2026: „}” rătăcit din răspunsul JSON al modelului
    t = re.sub(r"([!?])\1+", r"\1", t)
    t = re.sub(r"\s+", " ", t).strip(" |·•—–-:,;")
    letters = [c for c in t if c.isalpha()]
    if len(letters) >= 12 and sum(c.isupper() for c in letters) > 0.7 * len(letters):
        t = t[:1].upper() + t[1:].lower()
    if limit and len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:–-") + "…"
    return t


def meta_description(page):
    """Descrierea articolului din pagina lui (og:description / description)."""
    for rx in (r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']{20,})',
               r'<meta[^>]+content=["\']([^"\']{20,})["\'][^>]+property=["\']og:description',
               r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']{20,})'):
        m = re.search(rx, page or "", re.I)
        if m:
            return re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()[:800]
    return ""


_BODY_DROP = re.compile(r"<(script|style|noscript|nav|aside|footer|header|form|figure|iframe|svg)\b.*?</\1\s*>", re.I | re.S)


def article_body(page):
    """Textul propriu-zis al articolului: paragrafele <p> din <article> (sau din pagină, fără meniu, coloane laterale,
    subsol), fără paragrafele făcute mai ales din linkuri („Citește și”, știri asemănătoare). 09.12.2026: numele
    unei persoane din „Ultimele știri” de pe marginea paginii nu înseamnă că articolul e despre ea."""
    if not page:
        return ""
    pg = _BODY_DROP.sub(" ", page)
    m = re.search(r"<article\b.*?</article\s*>", pg, re.I | re.S)
    if m and len(re.findall(r"<p\b", m.group(0), re.I)) >= 2:
        pg = m.group(0)
    out = []
    for par in re.findall(r"<p\b[^>]*>(.*?)</p\s*>", pg, re.I | re.S):
        txt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", par))).strip()
        links = " ".join(re.findall(r"<a\b[^>]*>(.*?)</a\s*>", par, re.I | re.S))
        ltxt = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", links))).strip()
        if len(txt) < 25 or len(ltxt) > 0.5 * len(txt):
            continue
        out.append(txt)
    return " ".join(out)[:30000]


def h1_text(page):
    m = re.search(r"<h1\b[^>]*>(.*?)</h1\s*>", page or "", re.I | re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip() if m else ""


def verify_search_hits(events, matcher):
    """09.12.2026 (TV8, litigiul mitropoliilor, pus sub Plahotniuc): știrile atribuite unei persoane doar pentru că
    Google News le-a găsit căutând numele ei (it["prin_cautare"], titlul n-o numește) trec numai dacă numele ei
    apare în articolul însuși (titlul paginii, descrierea, paragrafele textului). Altfel nu se publică și nu intră
    în dosar. Întoarce câte au fost oprite."""
    n = 0
    for e in events:
        it = e.get("item") or {}
        if e.get("type") != "news" or not it.get("prin_cautare"):
            continue
        body = it.get("corp")
        if body is None:
            if os.environ.get("MONITOR_NO_LINKCHECK"):
                body = it.get("summary", "")
            else:
                page = article_page(it.get("article") or google_news_url(it.get("link", "")))
                body = " ".join((h1_text(page), meta_description(page), article_body(page)))
        found = [x for x in e.get("persons", []) if x in matcher.in_text(body or "")]
        if found:
            e["persons"] = found
            it["mentiune_verificata"] = True
            continue
        e["quiet"], e["stale"], e["persons"] = "fara_mentiune", "persoana nu e numită în articol", []
        if e.get("rec") is not None:
            e["rec"]["persons"] = []
        n += 1
    return n


def item_text(it):
    """Textul din care se scrie descrierea: postarea Telegram întreagă, descrierea paginii sau rezumatul din flux."""
    if it.get("tg"):
        return (it.get("summary") or "")[:1200]
    for t in (it.get("desc"), it.get("summary")):
        t = re.sub(r"\s+", " ", t or "").strip()
        # rezumatul Google News repetă doar titlul și publicația
        if len(t) >= 40 and similar(title_tokens(t), title_tokens(it.get("title_orig") or it.get("title", ""))) < 0.8:
            return t[:1200]
    return ""


ONEST_SYSTEM = """Redactezi în limba română pentru un canal Telegram de monitorizare a sancțiunilor din Republica Moldova, citit pe telefon. Stilul este „Onest Light”: neutru, clar, sobru, fără adjective evaluative, fără emoji, fără majuscule de efect, fără ghilimele inutile și fără să preiei tonul sau formulările sursei.
Pentru fiecare noutate primești titlul original (adesea în rusă), textul disponibil, sursa și persoanele urmărite pe care le vizează. Întoarce:
- „titlu”: titlul rescris, factual, maximum 90 de caractere, fără punct la final;
- „descriere”: 1-2 propoziții (maximum 260 de caractere) care spun ce s-a întâmplat, folosind DOAR informația primită. Afirmațiile sursei se atribuie („potrivit sursei”, „scrie canalul”). Pentru persoanele fără condamnare definitivă folosește „acuzat”, „inculpat”, nu „vinovat”. Nu numi publicația (numele ei se adaugă automat). Dacă textul nu spune mai mult decât titlul, descrierea e un șir gol.
Limba: traduci tu din original, ca un traducător profesionist, în română literară corectă. Verifică acordul gramatical (ex. „Новое руководство Гагаузии” = „Noua conducere a Găgăuziei”, nu „Noi conducere”), diacriticele (ș, ț, ă, â, î) și majuscula la numele proprii și geografice (Găgăuzia, Comrat, Chișinău, Moldova). Numele proprii în grafia românească (Шор → Șor, Гуцул → Guțul, Плахотнюк → Plahotniuc, Бабуцкий → Babuțchi).
Fiecare noutate e despre UN singur subiect. Dacă textul e un rând dintr-un rezumat cu mai multe știri, scrie doar despre acel rând; nu amesteca alte știri și nu atribui persoanei urmărite fapte care, în text, privesc pe altcineva.
La final, „rav”: evaluare de o propoziție pentru fiecare câmp (riscuri, amenințări, vulnerabilități), doar pe baza noutăților primite, prudentă, fără concluzii neconfirmate de surse."""

ONEST_CHECK_SYSTEM = """Ești corector și verificator de fapte pentru un canal Telegram în limba română despre sancțiunile din Republica Moldova. Primești, pentru fiecare noutate, textul sursei (original, adesea în rusă) și o ciornă în română (titlu și descriere).
Verifică și corectează ciorna:
1. gramatica, acordul, diacriticele și majusculele (nume proprii și geografice: Găgăuzia, Comrat, Chișinău); traducerea trebuie să redea exact sensul originalului;
2. faptele: ciorna nu are voie să spună nimic ce nu e în textul sursei și nu are voie să atribuie unei persoane fapte care, în sursă, privesc pe altcineva; dacă textul sursei conține mai multe știri, ciorna trebuie să rămână doar la cea despre persoanele indicate;
3. stilul: neutru, fără emoji și fără adjective evaluative; titlul maximum 90 de caractere, fără punct final; descrierea maximum 260 de caractere.
Întoarce pentru fiecare noutate titlul și descrierea finale (identice cu ciorna dacă sunt corecte) și „corectat”: true dacă ai schimbat ceva."""

ONEST_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["stiri", "rav"],
    "properties": {
        "stiri": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                             "required": ["i", "titlu", "descriere"],
                                             "properties": {"i": {"type": "integer"}, "titlu": {"type": "string"},
                                                            "descriere": {"type": "string"}}}},
        "rav": {"type": "object", "additionalProperties": False,
                "required": ["riscuri", "amenintari", "vulnerabilitati"],
                "properties": {"riscuri": {"type": "string"}, "amenintari": {"type": "string"},
                               "vulnerabilitati": {"type": "string"}}},
    },
}


ONEST_CHECK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["stiri"],
    "properties": {"stiri": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["i", "titlu", "descriere", "corectat"],
        "properties": {"i": {"type": "integer"}, "titlu": {"type": "string"}, "descriere": {"type": "string"},
                       "corectat": {"type": "boolean"}}}}},
}

# Prețuri Claude în dolari pe milion de tokeni (intrare, ieșire), pentru bugetul lunar al cheii API (cont mic).
CLAUDE_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
CLAUDE_USE = []  # (model, tokeni intrare, tokeni ieșire) în rularea curentă


def claude_cost(model, tin, tout):
    pin, pout = CLAUDE_PRICES.get(model, (4.0, 20.0))
    return (tin * pin + tout * pout) / 1e6


def claude_spent(state, month=None):
    month = month or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    return float((state.get("claude_cost") or {}).get(month, 0.0))


def claude_record(state):
    """Adaugă în stare costul estimat al apelurilor Claude din rularea curentă (pe luni, ultimele 12)."""
    if not CLAUDE_USE:
        return 0.0
    cost = sum(claude_cost(*u) for u in CLAUDE_USE)
    CLAUDE_USE.clear()
    book = state.setdefault("claude_cost", {})
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    book[month] = round(book.get(month, 0.0) + cost, 4)
    for old in sorted(book)[:-12]:
        del book[old]
    return cost


def _claude_json(system, content, schema, model, max_tokens=8000, timeout=90):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    base = {"model": model, "max_tokens": max_tokens, "system": system,
            "messages": [{"role": "user", "content": content}]}
    for oc in ({"effort": "low", "format": {"type": "json_schema", "schema": schema}}, {"effort": "low"}):
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(dict(base, output_config=oc)).encode(),
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                              "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 400:
                continue  # fără ieșire structurată: încercăm o dată fără schemă
            return None
        except Exception:  # noqa: BLE001
            return None
        u = out.get("usage") or {}
        CLAUDE_USE.append((model, u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                           u.get("output_tokens", 0)))
        if out.get("stop_reason") not in (None, "end_turn", "stop_sequence"):
            return None
        raw = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")
        try:
            return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        except ValueError:
            return None
    return None


ONEST_MODEL = "claude-sonnet-5-5"     # traducere + redactare pentru canal (05.12.2026: Sonnet în loc de Haiku)
ONEST_FALLBACK = "claude-haiku-5-5"   # când bugetul lunar e consumat sau Sonnet nu răspunde


def onest_models(state, cfg):
    """(modelul de redactare, dacă se face și verificarea). Peste bugetul lunar al cheii API: Haiku, fără verificare."""
    budget = float(cfg.get("claude_buget_lunar_usd", 3.0))
    if claude_spent(state) >= budget:
        return ONEST_FALLBACK, False
    return cfg.get("onest_model", ONEST_MODEL), bool(cfg.get("onest_verificare", True))


def onest_verify(out, news, model, matcher=None):
    """A doua trecere: corectură (gramatică, majuscule, sens) și verificarea faptelor față de textul sursei.
    Modifică „out” pe loc; la eroare ciorna rămâne cum e."""
    drafts = []
    for x in out.get("stiri") or []:
        try:
            it = news[int(x.get("i"))]["item"]
        except (TypeError, ValueError, IndexError):
            continue
        drafts.append(f"[{x['i']}] Text sursă: {onest_clean(it.get('title_orig') or it.get('title', ''), 300)}. "
                      f"{onest_clean(item_text(it), 1200)}\n"
                      f"Persoane vizate: {', '.join(matcher.name_of(n) if matcher else str(n) for n in news[int(x['i'])]['persons'])}\n"
                      f"Ciornă titlu: {x.get('titlu', '')}\nCiornă descriere: {x.get('descriere', '')}")
    if not drafts:
        return
    chk = _claude_json(ONEST_CHECK_SYSTEM, "\n\n".join(drafts), ONEST_CHECK_SCHEMA, model)
    fixed = {}
    for y in (chk or {}).get("stiri") or []:
        if isinstance(y.get("i"), int) and (y.get("titlu") or "").strip():
            fixed[y["i"]] = y
    for x in out.get("stiri") or []:
        y = fixed.get(x.get("i"))
        if y and not looks_cut(y["titlu"], x.get("titlu", "")):
            x["titlu"], x["descriere"] = y["titlu"], y.get("descriere", "")


def onest_apply(events, matcher, state, cfg):
    """Titlu rescris + descriere narativă pentru fiecare știre publicată (Claude Haiku, cu memorie în stare);
    fără cheie API sau la eroare: titlul curățat și primele propoziții din textul sursei.
    Întoarce evaluarea RAV a rulării (dict) sau None."""
    news = [e for e in events if e["type"] == "news"]
    if not news and not events:
        return None
    cache = state.setdefault("onest_cache", {})
    todo, material = [], []
    for i, e in enumerate(news):
        it = e["item"]
        k = hashlib.sha1((it.get("link") or it.get("title", "")).encode()).hexdigest()[:16]
        e["_ok"] = k
        if k in cache:
            it["onest_title"], it["onest_desc"] = cache[k]
            continue
        todo.append(e)
        who = ", ".join(matcher.name_of(n) for n in e["persons"]) if matcher else ""
        # 05.12: doar originalul; traducerea automată Google dată ca „Titlu în română” trăgea în jos calitatea
        material.append(f"[{i}] Titlu original: {onest_clean(it.get('title_orig') or it.get('title', ''), 300)}\n"
                        f"Persoane urmărite vizate: {who}\n"
                        f"Sursa: {'canal Telegram' if it.get('tg') else 'presă'}"
                        f"{' (un rând dintr-o postare-rezumat cu mai multe știri)' if it.get('digest') else ''}\n"
                        f"Text: {onest_clean(item_text(it), 1200)}")
    lists = [re.sub(r"<[^>]+>", "", e["text"]) for e in events if e["type"] != "news"]
    rav = None
    want_rav = cfg.get("daily_rav", True) and (news or lists)
    if (material or want_rav) and not os.environ.get("MONITOR_NO_TRANSLATE"):
        content = ("NOUTĂȚI DE RESCRIS:\n\n" + ("\n\n".join(material) or "(niciuna, doar evaluarea RAV)")
                   + "\n\nALTE NOUTĂȚI ALE RULĂRII (doar pentru RAV):\n"
                   + "\n".join(f"- {onest_clean(it['item'].get('onest_title') or it['item'].get('title', ''), 200)}"
                               for it in news if not any(it is t for t in todo))
                   + "\n" + "\n".join(f"- {x[:400]}" for x in lists))
        model, check = onest_models(state, cfg)
        out = _claude_json(ONEST_SYSTEM, content, ONEST_SCHEMA, model)
        if out is None and model != ONEST_FALLBACK:
            out = _claude_json(ONEST_SYSTEM, content, ONEST_SCHEMA, ONEST_FALLBACK)  # Sonnet indisponibil: Haiku
            check = False
        if isinstance(out, dict) and check and material:
            onest_verify(out, news, model, matcher)
        if isinstance(out, dict):
            for x in out.get("stiri") or []:
                try:
                    e = news[int(x.get("i"))]
                except (TypeError, ValueError, IndexError):
                    continue
                t = onest_clean(x.get("titlu", ""), 120)
                d = onest_clean(x.get("descriere", ""), 320)
                if t and not looks_cut(t, ""):
                    e["item"]["onest_title"], e["item"]["onest_desc"] = fix_names(t), fix_names(d)
            r = out.get("rav") or {}
            if all(isinstance(r.get(k), str) and r.get(k).strip() for k in ("riscuri", "amenintari", "vulnerabilitati")):
                rav = {k: onest_clean(r[k], 300) for k in ("riscuri", "amenintari", "vulnerabilitati")}
    for e in news:
        it = e["item"]
        if not it.get("onest_title"):  # rezerva fără Claude: textul sursei, curățat
            it["onest_title"] = onest_clean(clean_title(it.get("title", "")), 140)
            txt = onest_clean(item_text(it))
            if txt and it.get("tg"):
                txt = txt[len(onest_clean(clean_title(it.get("title_orig") or it.get("title", "")))):].strip(" .:—–-")
            d = first_sentences(txt, 2)[:300] if txt else ""
            if d and needs_ro(d):
                d = to_ro(state, d)
            it["onest_desc"] = d if d and similar(title_tokens(d), title_tokens(it["onest_title"])) < 0.7 else ""
        else:
            cache[e["_ok"]] = [it["onest_title"], it.get("onest_desc", "")]
        e.pop("_ok", None)
    if len(cache) > 3000:
        for old in list(cache)[:1000]:
            del cache[old]
    return rav


def rav_block(rav):
    if not rav:
        return ""
    return ("📊 <b>Evaluare RAV</b>\n"
            f"<b>Riscuri:</b> {esc(rav['riscuri'])}\n"
            f"<b>Amenințări:</b> {esc(rav['amenintari'])}\n"
            f"<b>Vulnerabilități:</b> {esc(rav['vulnerabilitati'])}")


# ───────────────────────── știrile grupate pe persoană (08.12.2026, cerut de utilizatoare) ─────────────────────────
# În canal: un singur paragraf narativ pe persoană, care îmbină toate știrile despre ea și despre organizațiile
# ei din „Organizații” (ex. Irina Vlah + Partidul „Inima Moldovei”, Ilan Șor + Partidul „Șor”, Victorie, A7 …).
# Fără linie separată „Sursa:”: hyperlinkurile sunt în text, pe numele publicației. Rămân „(neverificat)” și
# „(presă de stat rusă)” după link și evaluarea RAV la final.

ORGANIZATII = os.path.join(HERE, "site", "continut", "organizatii.json")
_ORG_LINKS = None


def _pid(x):
    """„07-irina-vlah” → 7, „A01-iurie-leanca” → „A01” (cheia n din persons.json / persoane_auto.json)."""
    head = str(x).split("-", 1)[0]
    return int(head) if head.isdigit() else head


def org_links():
    """{„O09”: [7], „O01”: [1, 6, 3, 5, 10], …} — persoanele de care e legată fiecare organizație (legat_de)."""
    global _ORG_LINKS
    if _ORG_LINKS is None:
        _ORG_LINKS = {o["n"]: [_pid(x) for x in o.get("legat_de", [])]
                      for o in load_json(ORGANIZATII, []) if isinstance(o, dict) and o.get("n")}
    return _ORG_LINKS


def is_org(n):
    return isinstance(n, str) and n[:1] == "O" and n[1:].isdigit()


# 09.12.2026 (cerut de utilizatoare): în postare, știrile merg de la cele mai importante la cele mai puțin importante.
# Importanța = ce s-a întâmplat (decizie oficială / sancțiune nouă / acțiune judiciară > alt subiect de sancțiuni)
# + nivelul sursei (A1 oficial … A5 Telegram neconfirmat) + câte publicații au scris același lucru + cine e vizat
# (persoană din registru > persoană conexă). Fără Claude, fără cost.
DECISION_STEMS = [
    # sancțiuni noi, desemnări, decizii oficiale
    "sanctiuni noi", "noi sanctiuni", "noile sanctiuni", "a sanctionat", "au sanctionat", "a impus sanctiuni",
    "au impus sanctiuni", "impune sanctiuni", "sanctionat de", "sanctionata de", "sanctionati de", "inclus pe lista",
    "inclusa pe lista", "inclusi pe lista", "inclus in lista", "inclusa in lista", "inclusi in lista",
    "extins lista", "extinde lista", "prelungit sanctiun", "prelungeste sanctiun", "designated",
    "ofac", "a ridicat sanctiun", "exclus de pe lista", "scos de pe lista",
    "hotararea", "decizia curtii", "decizia instantei", "curtea constitutional", "dizolvat",
    "declarat neconstitutional", "interzis",
    # acțiuni judiciare
    "condamnat", "condamnata", "condamnati", "sentint", "a fost arestat", "a fost arestata", "arestat preventiv",
    "mandat de arest", "retinut", "retinuta", "perchezit", "extradat", "extradare", "extradarii", "confiscar",
    "sechestr", "trimis in judecata", "trimisa in judecata", "pus sub invinuire", "pusa sub invinuire", "dat in urmarire",
    "ввел санкц", "ввели санкц", "ввела санкц", "новые санкц", "санкции против", "продлил санкц", "внесен в список",
    "внесла в список", "приговор", "осужден", "осуждена", "задержан", "арестован", "арестована", "экстрадир", "обыск",
    "объявлен в розыск", "конфиск",
]
LEVEL_POINTS = {"A1": 30, "A2": 20, "A3": 10, "A4": 0, "A5": -5}


def news_importance(e):
    """Cât de importantă e știrea pentru canal (număr mai mare = mai sus în postare). Se păstrează în e["imp"]."""
    if "imp" in e:
        return e["imp"]
    it = e.get("item") or {}
    text = " ".join(it.get(k) or "" for k in ("title", "title_orig", "onest_title", "onest_desc"))
    t = " " + norm(text) + " "
    score = 0
    if any(" " + st in t for st in DECISION_STEMS):
        score += 40
    elif sanctions_related(text):
        score += 15
    url = it.get("article") or it.get("link") or ""
    outlet = it.get("outlet") or ""
    try:
        score += LEVEL_POINTS.get(source_level(outlet, url), 0)
    except Exception:  # noqa: BLE001 — lista de niveluri lipsește (ex. teste): nivelul nu contează
        pass
    score += 5 * min(len((e.get("rec") or {}).get("also_links") or []), 4)  # aceeași știre, mai multe publicații
    ppl = e.get("persons") or []
    if any(isinstance(n, int) or (isinstance(n, str) and n.isdigit()) for n in ppl):
        score += 10  # persoană din registrul sancționaților
    elif any(is_org(n) for n in ppl):
        score += 5
    if it.get("sna"):
        score += 5
    e["imp"] = score
    return score


def group_importance(g):
    """Importanța unui grup (persoană): cea mai importantă știre a lui, plus puțin pentru fiecare știre în plus."""
    return max((news_importance(e) for e in g["events"]), default=0) + 2 * min(len(g["events"]) - 1, 5)


def news_groups(news):
    """Știrile rulării grupate pe persoană: [{"key": n, "orgs": [O..], "events": [...]}], cele mai importante întâi
    (09.12.2026: news_importance / group_importance; înainte: cele cu mai multe știri).
    Știrea cu mai multe persoane merge la persoana cu cele mai multe știri în rulare. Știrea doar despre o
    organizație merge la persoana legată de ea care are știri în rulare; altfel la singura persoană legată
    (ex. „Moldova Mare” → Victoria Furtună); altfel organizația rămâne grup separat."""
    links = org_links()
    freq = {}
    for e in news:
        for n in e.get("persons") or []:
            if not is_org(n):
                freq[n] = freq.get(n, 0) + 1
    groups, order = {}, []
    for e in news:
        ppl = [n for n in e.get("persons") or [] if not is_org(n)]
        orgs = [n for n in e.get("persons") or [] if is_org(n)]
        if e["item"].get("tg_owner") in ppl:  # postarea de pe canalul propriu rămâne la proprietarul canalului
            key = e["item"]["tg_owner"]
        elif ppl:
            key = max(ppl, key=lambda n: (freq.get(n, 0), -ppl.index(n)))
        elif orgs:
            cand = [p for o in orgs for p in links.get(o, [])]
            here = [p for p in cand if freq.get(p)]
            if here:
                key = max(here, key=lambda n: (freq[n], -here.index(n)))
            elif len(links.get(orgs[0], [])) == 1:
                key = links[orgs[0]][0]
            else:
                key = orgs[0]
        else:
            key = None
        if key not in groups:
            groups[key] = {"key": key, "orgs": [], "events": []}
            order.append(key)
        g = groups[key]
        g["events"].append(e)
        for o in orgs:
            if o != key and o not in g["orgs"]:
                g["orgs"].append(o)
    out = [groups[k] for k in order]
    for g in out:  # în grup: cea mai importantă știre întâi (paragraful începe cu ea)
        g["events"].sort(key=lambda e: -news_importance(e))
    # grupurile: cel cu cea mai importantă știre întâi; la egalitate, cel cu mai multe știri
    return sorted(out, key=lambda g: (-group_importance(g), -len(g["events"])))


def group_title(g, matcher):
    if g["key"] is None:
        return "Alte noutăți"
    name = matcher.name_of(g["key"]) if matcher else str(g["key"])
    orgs = [matcher.name_of(o) if matcher else o for o in g["orgs"]]
    return name + (" · " + ", ".join(orgs) if orgs else "")


def group_icon(g):
    icons = [news_icon(e["item"].get("title_orig") or e["item"].get("title", "")) for e in g["events"]]
    flags = [i for i in icons if i not in ("👤",) and len(i) == 2 and all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in i)]
    if flags:
        return flags[0]
    real = [i for i in icons if i != "👤"]
    return max(real, key=real.count) if real else "👤"


def news_link(e, matcher, label=None, inside=False, unverified=True):
    """Hyperlinkul unei știri, pe numele publicației (sau pe `label`), cu marcajele care trebuie să rămână vizibile.
    `inside`: linkul stă deja într-o paranteză, deci marcajele vin după virgulă, nu în altă paranteză."""
    it = e["item"]
    url = it.get("article") or it["link"]
    outlet = (it.get("outlet") or source_outlet(it["title"]) or domain(url)).replace("Telegram · ", "")
    if label is None:
        label = "canalul propriu de Telegram" if it.get("tg_owner") else outlet
    marks = ([STATE_MEDIA_LABEL] if state_media(outlet, url) else []) + (["neverificat"] if it.get("tg") and unverified else [])
    tag = "".join((f", <i>{x}</i>" if inside else f" <i>({x})</i>") for x in marks)
    return f'<a href="{esc(url)}">{esc(label)}</a>{tag}'


def _sentence_with_link(text, link):
    s = end_dot(text)
    return f"{s[:-1]} ({link}){s[-1]}" if s else ""


def group_fallback(g, matcher, compact=False, tmax=None):
    """Paragraful fără Claude: descrierile știrilor una după alta, fiecare cu publicația legată în text.
    `compact` (când mesajul e prea lung): doar titlurile, fiecare titlu fiind el însuși hyperlinkul."""
    parts = []
    for e in g["events"]:
        it = e["item"]
        title = onest_title(it, tmax)
        if compact:
            parts.append(news_link(e, matcher, title.rstrip(".")) + ".")
        else:
            parts.append(_sentence_with_link(esc(it.get("onest_desc") or title), news_link(e, matcher, inside=True)))
    return " ".join(p for p in parts if p)


_LINK_MARK = re.compile(r"\[([^\[\]]{1,200})\]\((\d+)\)")


def paragraph_html(text, idx_events, matcher):
    """Textul lui Claude cu marcaje [frază](k) → HTML Telegram: fiecare marcaj devine hyperlinkul știrii k.
    Știrile pe care Claude nu le-a legat primesc publicația în paranteză la final, ca nimic să nu rămână fără sursă."""
    out, used, pos = [], set(), 0
    for mm in _LINK_MARK.finditer(text):
        out.append(esc(fix_names(text[pos:mm.start()])))
        k = int(mm.group(2))
        if k in idx_events and k not in used:
            out.append(news_link(idx_events[k], matcher, fix_names(mm.group(1).strip())))
            used.add(k)
        else:
            out.append(esc(fix_names(mm.group(1))))
        pos = mm.end()
    out.append(esc(fix_names(text[pos:])))
    html_ = re.sub(r"\s+", " ", "".join(out)).strip()
    missing = [k for k in idx_events if k not in used]
    if missing:
        html_ = end_dot(html_) + " " + "Vezi și " + ", ".join(news_link(idx_events[k], matcher) for k in missing) + "."
    return html_


GROUP_SYSTEM = """Redactezi în limba română pentru un canal Telegram de monitorizare a sancțiunilor din Republica Moldova, citit pe telefon. Stil „Onest Light”: neutru, clar, sobru, fără adjective evaluative, fără emoji.
Primești noutățile rulării grupate pe persoană (uneori și organizațiile ei: partid, bloc, fundație, companie). Fiecare noutate are un număr [k], un titlu, o descriere, publicația și marcaje.
Noutățile fiecărui grup sunt date în ordinea importanței: prima e cea mai importantă, deci paragraful începe cu ea, iar cele minore vin la final.
Pentru FIECARE grup scrie UN singur paragraf narativ, cursiv, care îmbină toate noutățile grupului într-un text legat (nu o listă): ce s-a întâmplat, cu legături logice între fapte când ele există în material. Lungime: în jur de 350 de caractere pentru o noutate, cel mult 900 pentru un grup mare.
Reguli:
- folosește DOAR informația primită; nu adăuga fapte, cifre, date sau calificări; nu atribui persoanei fapte care, în material, privesc pe altcineva;
- afirmațiile surselor se atribuie („potrivit …”, „scrie …”, „a anunțat pe canalul său …”); pentru persoanele fără condamnare definitivă: „acuzat”, „inculpat”, niciodată „vinovat”;
- FIECARE noutate [k] din grup apare o singură dată ca hyperlink, scris exact așa: [numele publicației](k), de regulă după „potrivit”, „scrie”, „relatează” (ex. „potrivit [NewsMaker](3)”). Pentru canalul propriu al persoanei: „[pe canalul său de Telegram](k)”. Nu folosi alte paranteze drepte;
- nu scrie „neverificat”, „presă de stat rusă”, ora, nivelul sursei sau o listă de surse: acestea se adaugă automat;
- numele în grafia românească, diacritice corecte (ș, ț, ă, â, î), majuscule la numele proprii;
- dacă din titlu și descriere NU reiese nicio legătură a unei noutăți cu persoana (sau organizația) grupului, nu o pune în paragraf și nu explica de ce: treci numărul ei [k] în lista „fara_legatura”. Dacă niciuna dintre noutățile grupului nu are legătură cu persoana, paragraful rămâne gol.
Întoarce pentru fiecare grup numărul lui (g) și paragraful, iar separat lista „fara_legatura” (poate fi goală)."""

GROUP_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["grupuri", "fara_legatura"],
    "properties": {"grupuri": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["g", "paragraf"],
        "properties": {"g": {"type": "integer"}, "paragraf": {"type": "string"}}}},
                   "fara_legatura": {"type": "array", "items": {"type": "integer"}}},
}

# 09.12.2026 plasă de siguranță: textul scris de Claude spune chiar el că știrea n-are legătură cu persoana
# („nu reiese … legătura acesteia cu Vladimir Plahotniuc”, „mențiunea lui X nu are în text o legătură”)
NO_LINK_RE = re.compile(
    r"nu\s+(?:reies?e?|rezultă|rezulta|reiese|apare|există|exista|este\s+(?:explicată|precizată|clară|stabilită|menționată))"
    r"[^.]{0,160}?leg[ăa]tur"
    r"|(?:nicio|vreo|nici\s+o|fără|fara|lipsa|lipsește)\s+(?:\w+\s+){0,3}?leg[ăa]tur[ăia]\w*\s+(?:\w+\s+){0,4}?cu\b"
    r"|leg[ăa]tura\s+(?:acesteia|acestuia|lui|ei|sa|cu)[^.]{0,80}?nu\s+(?:este|e|reiese|apare|a\s+fost)"
    r"|nu\s+are\s+(?:\w+\s+){0,3}?(?:o\s+)?leg[ăa]tur"
    r"|nu\s+(?:este|e)\s+(?:numit|numită|menționat|menționată|mentionat|mentionata)\b"
    r"|nu\s+(?:o|îl|il)\s+(?:numește|numeste|menționează|mentioneaza)\b",
    re.I)


def says_no_link(text):
    return bool(NO_LINK_RE.search(re.sub(r"<[^>]+>", " ", text or "")))


def drop_unlinked(events, matcher):
    """Plasa de siguranță (09.12.2026): o noutate pe care Claude a semnalat-o „fără legătură” cu persoana sau al
    cărei text generat spune că nu reiese nicio legătură nu se publică și nu intră în dosar, dacă nici titlul,
    nici descrierea ei nu numesc persoana. Paragraful grupului ei se înlocuiește cu varianta fără Claude.
    Întoarce câte noutăți au fost oprite."""
    n = 0
    news = [e for e in events if e.get("type") == "news" and not e.get("quiet")]
    for e in news:
        it = e.get("item") or {}
        if not (e.get("fara_legatura") or says_no_link(e.get("par")) or says_no_link(it.get("onest_desc"))):
            continue
        named = set(matcher.in_text(" ".join((it.get("title", ""), it.get("title_orig", ""), it.get("summary", "")
                                               if it.get("tg") else it.get("desc", "")))))
        if it.get("tg_owner") or (named & set(e.get("persons", [])) and not it.get("prin_cautare")):
            continue  # știrea chiar numește persoana: rămâne (doar paragraful suspect se înlocuiește mai jos)
        e["quiet"], e["stale"], e["persons"] = "fara_legatura", "textul nu arată o legătură cu persoana", []
        if e.get("rec") is not None:
            e["rec"]["persons"] = []
        n += 1
    for e in news:  # paragraful care vorbește de o știre oprită sau spune „nicio legătură”: varianta fără Claude
        if e.get("par") and (says_no_link(e["par"]) or n and any(x.get("quiet") == "fara_legatura" and x.get("par") == e["par"]
                                                                  for x in news)):
            e["par_scos"] = e.pop("par")
    return n


def group_apply(events, matcher, state, cfg):
    """Câte un paragraf narativ pe persoană (Claude, același model și buget ca textul din canal).
    Pune paragraful (HTML) pe primul eveniment al grupului (`e["par"]`); fără cheie sau la eroare
    rămâne varianta fără Claude (group_fallback)."""
    news = [e for e in events if e["type"] == "news" and not e.get("quiet")]
    if not news or os.environ.get("MONITOR_NO_TRANSLATE") or not cfg.get("grupare_paragraf", True):
        return 0
    groups = news_groups(news)
    idx, blocks = {}, []
    for gi, g in enumerate(groups):
        lines = [f"GRUP {gi}: {group_title(g, matcher)}"]
        for e in g["events"]:
            k = len(idx)
            idx[k] = (gi, e)
            it = e["item"]
            outlet = (it.get("outlet") or domain(it.get("article") or it["link"])).replace("Telegram · ", "")
            marks = []
            if it.get("tg_owner"):
                marks.append(f"canalul propriu de Telegram al lui {matcher.name_of(it['tg_owner'])}")
            elif it.get("tg"):
                marks.append("canal de Telegram")
            if state_media(outlet, it.get("article") or it["link"]):
                marks.append("presă de stat rusă")
            lines.append(f"[{k}] Titlu: {onest_title(it)}\n    Descriere: {it.get('onest_desc') or '-'}\n"
                         f"    Publicația: {outlet}" + (f" ({'; '.join(marks)})" if marks else ""))
        blocks.append("\n".join(lines))
    model, _ = onest_models(state, cfg)
    out = _claude_json(GROUP_SYSTEM, "\n\n".join(blocks), GROUP_SCHEMA, model)
    if out is None and model != ONEST_FALLBACK:
        out = _claude_json(GROUP_SYSTEM, "\n\n".join(blocks), GROUP_SCHEMA, ONEST_FALLBACK)
    done = 0
    for k in (out or {}).get("fara_legatura") or []:
        if isinstance(k, int) and k in idx:
            idx[k][1]["fara_legatura"] = True
    for x in (out or {}).get("grupuri") or []:
        gi, txt = x.get("g"), (x.get("paragraf") or "").strip()
        if not isinstance(gi, int) or not 0 <= gi < len(groups) or not txt or re.search(r"\b(let me|wait,)", txt, re.I):
            continue
        mine = {k: e for k, (g2, e) in idx.items() if g2 == gi}
        par = paragraph_html(onest_clean(txt).replace("] (", "]("), mine, matcher)
        for e in groups[gi]["events"]:
            e["par"] = par
        done += 1
    return done


def fmt_group(g, matcher, mode="par", tmax=None):
    """Blocul unei persoane în canal: iconiță + nume bold (și organizațiile ei), apoi paragraful."""
    first = g["events"][0]
    body = first.get("par") if mode == "par" and first.get("par") else group_fallback(g, matcher, mode == "compact", tmax)
    return f"{group_icon(g)} <b>{esc(group_title(g, matcher))}</b>\n{body}"


# ───────────────────────── postarea „ca la Monitorul de securitate” (11.12.2026, cerut de utilizatoare) ─────────────────────────
# Modelul: o imagine sus, antetul „⚖️ Monitorul sancțiunilor RM · data”, câteva blocuri tematice scurte
# (emoji + titlu bold + 1–2 propoziții cu hyperlinkurile pe cuvintele din text), apoi „📊 Evaluare RAV” cu
# Riscuri / Amenințări / Vulnerabilități bold. Totul încape în legenda fotografiei (un singur mesaj pe telefon).
# Rămân marcajele „(neverificat)” și „(presă de stat rusă)” după link și nota de prezumție a nevinovăției.
# config "format_canal": "monitor" (implicit) | "persoane" (formatul vechi, grupat pe persoană, PR #103).

SUBJECT_SYSTEM = """Redactezi în limba română buletinul unui canal Telegram de monitorizare a sancțiunilor din Republica Moldova, citit pe telefon. Stil neutru, factual, sobru, foarte concis.
Primești noutățile rulării, numerotate [k], în ordinea importanței (prima e cea mai importantă). Fiecare are titlu, descriere, publicația, persoanele/organizațiile vizate și eventuale marcaje.
Scrie cel mult {n} SUBIECTE. Un subiect = un eveniment sau o temă (ex. „Dosarul finanțării ilegale a partidului „Șor””, „Sancțiuni noi ale Canadei”, „Găgăuzia”); noutățile despre același eveniment, chiar din publicații diferite, intră în același subiect. Ordinea subiectelor = ordinea importanței.
Pentru fiecare subiect:
- „emoji”: unul singur, potrivit temei: ⚖️ instanță, dosare, procurori; 🚫 sancțiuni noi sau ridicate; 🚨 rețineri, percheziții; 💰 finanțare ilegală, bani, bunuri; 🗳 alegeri, partide; 🏛 instituții, parlament, guvern; 🌐 evoluții regionale sau internaționale; 📢 propagandă, declarații publice; sau steagul țării care a decis sancțiunea;
- „titlu”: scurt, maximum 45 de caractere, fără punct, fără ghilimele inutile (numele persoanei sau al organizației poate fi titlul);
- „text”: 1–2 propoziții, în total cel mult 230 de caractere. Hyperlinkul fiecărei noutăți folosite se pune pe 2–5 CUVINTE din text care spun faptul (NU pe numele publicației), scris exact [cuvinte](k), ex. „Instanța a [prelungit arestul preventiv](3) al lui …”. Fiecare noutate [k] cel mult o dată.
Reguli:
- folosește DOAR informația primită; nu adăuga fapte, cifre, date sau calificări; nu atribui persoanei fapte care privesc pe altcineva;
- afirmațiile surselor se atribuie („potrivit procurorilor”, „a declarat”, „susține”); pentru persoanele fără condamnare definitivă: „acuzat”, „inculpat”, niciodată „vinovat”;
- nu scrie „neverificat”, „presă de stat rusă”, ora, nivelul sursei sau numele publicației: acestea se adaugă automat;
- numele în grafia românească, diacritice corecte (ș, ț, ă, â, î);
- noutățile minore care nu încap în {n} subiecte se lasă deoparte (rămân pe site); dacă din titlu și descriere NU reiese nicio legătură a unei noutăți cu persoana sau organizația vizată, nu o folosi și trece numărul ei în „fara_legatura”.
La final „rav”: câte O propoziție scurtă (cel mult 110 caractere) pentru riscuri, amenințări și vulnerabilități, doar pe baza noutăților primite, prudentă (riscurile ca posibilități; amenințările cu statutul: confirmată, contestată sau posibilă). Dacă nu rezultă nimic pentru o categorie, scrie exact: Nu rezultă din articolele selectate."""

SUBJECT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["subiecte", "fara_legatura", "rav"],
    "properties": {
        "subiecte": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["emoji", "titlu", "text"],
            "properties": {"emoji": {"type": "string"}, "titlu": {"type": "string"}, "text": {"type": "string"}}}},
        "fara_legatura": {"type": "array", "items": {"type": "integer"}},
        "rav": {"type": "object", "additionalProperties": False,
                "required": ["riscuri", "amenintari", "vulnerabilitati"],
                "properties": {"riscuri": {"type": "string"}, "amenintari": {"type": "string"},
                               "vulnerabilitati": {"type": "string"}}},
    },
}

SUBJECT_EMOJI = ("⚖️", "⚖", "🚫", "🚨", "💰", "🗳", "🗳️", "🏛", "🏛️", "🌐", "📢", "📌")


def is_flag(s):
    return len(s) == 2 and all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in s)


def subject_html(text, idx_events, matcher):
    """Textul unui subiect cu marcaje [cuvinte](k) → HTML Telegram. Întoarce (html, știrile legate în ordine).
    Spre deosebire de paragraph_html, nu adaugă „Vezi și”: o știre nelegată nu apare în acest subiect."""
    out, used, pos = [], [], 0
    for mm in _LINK_MARK.finditer(text):
        out.append(esc(fix_names(text[pos:mm.start()])))
        k = int(mm.group(2))
        if k in idx_events and k not in used:
            out.append(news_link(idx_events[k], matcher, fix_names(mm.group(1).strip()), unverified=False))
            used.append(k)
        else:
            out.append(esc(fix_names(mm.group(1))))
        pos = mm.end()
    out.append(esc(fix_names(text[pos:])))
    return re.sub(r"\s+", " ", "".join(out)).strip(), [idx_events[k] for k in used]


def subject_apply(events, matcher, state, cfg):
    """Subiectele tematice ale postării (Claude, același model și buget ca textul din canal).
    Întoarce (subiecte, rav): subiecte = [{"emoji", "titlu", "html", "events"}] în ordinea importanței; rav = dict sau None.
    Fără cheie sau la eroare: ([], None) → se folosește subject_fallback."""
    news = [e for e in events if e["type"] == "news" and not e.get("quiet")]
    if not news or os.environ.get("MONITOR_NO_TRANSLATE"):
        return [], None
    news = sorted(news, key=lambda e: -news_importance(e))
    idx, lines = {}, []
    for k, e in enumerate(news):
        idx[k] = e
        it = e["item"]
        url = it.get("article") or it["link"]
        outlet = (it.get("outlet") or domain(url)).replace("Telegram · ", "")
        marks = []
        if it.get("tg_owner"):
            marks.append(f"canalul propriu de Telegram al lui {matcher.name_of(it['tg_owner'])}")
        elif it.get("tg"):
            marks.append("canal de Telegram, neconfirmat")
        if state_media(outlet, url):
            marks.append("presă de stat rusă")
        who = ", ".join(matcher.name_of(n) for n in e.get("persons") or []) if matcher else ""
        lines.append(f"[{k}] Titlu: {onest_title(it)}\n    Descriere: {it.get('onest_desc') or '-'}\n"
                     f"    Vizați: {who or '-'}\n    Publicația: {outlet}" + (f" ({'; '.join(marks)})" if marks else ""))
    lists = [re.sub(r"<[^>]+>", "", e["text"])[:300] for e in events if e["type"] != "news" and e.get("text")]
    content = "NOUTĂȚI:\n\n" + "\n\n".join(lines)
    if lists:
        content += "\n\nMODIFICĂRI ÎN LISTELE OFICIALE (apar separat; doar pentru RAV):\n" + "\n".join(f"- {x}" for x in lists)
    n = int(cfg.get("max_subiecte_canal", 4))
    system = SUBJECT_SYSTEM.replace("{n}", str(n))
    model, _ = onest_models(state, cfg)
    out = _claude_json(system, content, SUBJECT_SCHEMA, model)
    if out is None and model != ONEST_FALLBACK:
        out = _claude_json(system, content, SUBJECT_SCHEMA, ONEST_FALLBACK)
    if not isinstance(out, dict):
        return [], None
    for k in out.get("fara_legatura") or []:
        if isinstance(k, int) and k in idx:
            idx[k]["fara_legatura"] = True
    subjects = []
    for x in (out.get("subiecte") or [])[:n]:
        txt = onest_clean(x.get("text") or "").replace("] (", "](")
        if not txt or re.search(r"\b(let me|wait,)", txt, re.I):
            continue
        body, evs = subject_html(txt, idx, matcher)
        evs = [e for e in evs if not e.get("fara_legatura")]
        if not evs:
            continue  # subiect fără nicio știre legată: nu are sursă, nu se publică
        emoji = (x.get("emoji") or "").strip()
        if emoji not in SUBJECT_EMOJI and not is_flag(emoji):
            emoji = news_icon(onest_title(evs[0]["item"])) if news_icon(onest_title(evs[0]["item"])) != "👤" else "📌"
        for e in evs:
            e["par"] = body  # pentru plasa de siguranță drop_unlinked
        subjects.append({"emoji": emoji, "titlu": onest_clean(x.get("titlu") or "", 60).rstrip("."), "html": body,
                         "events": evs})
    r = out.get("rav") or {}
    rav = None
    if all(isinstance(r.get(k), str) and r.get(k).strip() for k in ("riscuri", "amenintari", "vulnerabilitati")):
        rav = {k: onest_clean(r[k], 160) for k in ("riscuri", "amenintari", "vulnerabilitati")}
    return subjects, rav


def subject_fallback(news, matcher, n=4):
    """Subiectele fără Claude: câte unul pe persoană (news_groups), cu știrea cea mai importantă a ei."""
    out = []
    for g in news_groups(news)[:n]:
        e = g["events"][0]
        it = e["item"]
        title = onest_title(it, 110)
        desc = it.get("onest_desc") or ""
        if desc:
            body = _sentence_with_link(esc(desc), news_link(e, matcher, inside=True, unverified=False))
        else:
            body = news_link(e, matcher, title.rstrip("."), unverified=False) + "."
        out.append({"emoji": group_icon(g) if group_icon(g) != "👤" else "📌",
                    "titlu": group_title(g, matcher), "html": body, "events": [e]})
    return out


# ───────────────────────── formatul „listă” (11.12.2026, cerut de utilizatoare, model RadarPolitic) ─────────────────────────
# O știre pe rând (1–2 rânduri pe telefon): emoji tematic (sau steaguri), hyperlink pe SUBIECT (persoana, instituția sau
# publicația), apoi faptul în bold; declarațiile directe în bold italic. Fără paragrafe, fără blocuri cu titluri.
# Știrile separate prin rând gol; la final „🤝 <link canal>” (config „link_canal”). config "format_canal": "lista".

LINE_SYSTEM = """Redactezi în limba română rândurile unui canal Telegram de monitorizare a sancțiunilor din Republica Moldova, citit pe telefon. Stil de știre scurtă, neutru, factual.
Primești noutățile rulării, numerotate [k], în ordinea importanței. Pentru FIECARE noutate folosită scrie UN rând:
- „k”: numărul noutății;
- „emoji”: unul (sau steagurile țărilor implicate, ex. 🇲🇩🇪🇺), potrivit temei: ⚖️ instanță, dosare, procurori; 🚫 sancțiuni; 🚨 rețineri, percheziții; 💰 bani, bunuri, finanțare; 🗳 alegeri, partide; 🏛 instituții; 📢 declarații;
- „subiect”: cine face sau spune (persoana, instituția) — 1–4 cuvinte, exact cum apar în rând; dacă nu e clar cine, numele publicației;
- „text”: restul rândului, după subiect, cel mult 140 de caractere, fără punct final. Dacă e o declarație directă, „citat” = true și „text” e chiar declarația, între ghilimele „…”; altfel „citat” = false și „text” continuă propoziția (ex. subiect „Procuratura Anticorupție”, text „a trimis în judecată dosarul lui …”).
Reguli:
- folosește DOAR informația primită; nu adăuga fapte; afirmațiile surselor se atribuie; pentru persoanele fără condamnare definitivă „acuzat”, „inculpat”, niciodată „vinovat”;
- noutățile despre același eveniment (publicații sau limbi diferite) → un singur rând, cu cea mai importantă;
- nu scrie „neverificat”, „presă de stat rusă”, ora sau nivelul sursei;
- numele în grafia românească, diacritice corecte;
- dacă din titlu și descriere NU reiese nicio legătură a unei noutăți cu persoana vizată, nu o folosi și trece numărul ei în „fara_legatura”.
La final „rav”: câte O propoziție scurtă (cel mult 110 caractere) pentru riscuri, amenințări și vulnerabilități, prudentă; dacă nu rezultă nimic: Nu rezultă din articolele selectate."""

LINE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["randuri", "fara_legatura", "rav"],
    "properties": {
        "randuri": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["k", "emoji", "subiect", "text", "citat"],
            "properties": {"k": {"type": "integer"}, "emoji": {"type": "string"}, "subiect": {"type": "string"},
                           "text": {"type": "string"}, "citat": {"type": "boolean"}}}},
        "fara_legatura": {"type": "array", "items": {"type": "integer"}},
        "rav": SUBJECT_SCHEMA["properties"]["rav"],
    },
}


def _line_emoji(x, e):
    em = (x or "").strip()
    if em in SUBJECT_EMOJI or (em and all(is_flag(em[i:i + 2]) for i in range(0, len(em), 2)) and len(em) % 2 == 0):
        return em
    ic = news_icon(onest_title(e["item"]))
    return ic if ic != "👤" else "📌"


def line_html(e, matcher, emoji, subject, text, quote):
    """Un rând: emoji, subiectul cu hyperlink (+ „presă de stat rusă”), faptul bold sau citatul bold italic."""
    subject = fix_names(onest_clean(subject or "", 60)).rstrip(":")
    text = fix_names(onest_clean(text or "", 200)).rstrip(".")
    if not subject:
        subject = (e["item"].get("outlet") or domain(e["item"].get("article") or e["item"]["link"])).replace("Telegram · ", "")
    link = news_link(e, matcher, subject, unverified=False)
    body = f": <b><i>{esc(text)}</i></b>" if quote else f" <b>{esc(text)}</b>"
    return f"{emoji} {link}{body}"


def line_fallback(e, matcher):
    """Rândul fără Claude: emoji după titlu, link pe publicație, apoi titlul rescris în bold."""
    it = e["item"]
    outlet = (it.get("outlet") or domain(it.get("article") or it["link"])).replace("Telegram · ", "")
    title = fix_names(onest_title(it, 140)).rstrip(".")
    return f"{_line_emoji('', e)} {news_link(e, matcher, outlet, unverified=False)}: <b>{esc(title)}</b>"


def line_apply(events, matcher, state, cfg):
    """Rândurile postării (Claude). Întoarce (rânduri, rav): rânduri = [{"html", "events"}] în ordinea importanței.
    Fără cheie sau la eroare: ([], None) → line_fallback pentru fiecare știre."""
    news = [e for e in events if e["type"] == "news" and not e.get("quiet")]
    if not news or os.environ.get("MONITOR_NO_TRANSLATE"):
        return [], None
    news = sorted(news, key=lambda e: -news_importance(e))
    idx, rows = {}, []
    for k, e in enumerate(news):
        idx[k] = e
        it = e["item"]
        url = it.get("article") or it["link"]
        outlet = (it.get("outlet") or domain(url)).replace("Telegram · ", "")
        who = ", ".join(matcher.name_of(n) for n in e.get("persons") or [])
        rows.append(f"[{k}] Titlu: {onest_title(it)}\n    Descriere: {it.get('onest_desc') or '-'}\n"
                    f"    Vizați: {who or '-'}\n    Publicația: {outlet}")
    model, _ = onest_models(state, cfg)
    content = "NOUTĂȚI:\n\n" + "\n\n".join(rows)
    out = _claude_json(LINE_SYSTEM, content, LINE_SCHEMA, model)
    if out is None and model != ONEST_FALLBACK:
        out = _claude_json(LINE_SYSTEM, content, LINE_SCHEMA, ONEST_FALLBACK)
    if not isinstance(out, dict):
        return [], None
    for k in out.get("fara_legatura") or []:
        if isinstance(k, int) and k in idx:
            idx[k]["fara_legatura"] = True
    lines, used = [], set()
    for x in out.get("randuri") or []:
        k = x.get("k")
        if not isinstance(k, int) or k not in idx or k in used or idx[k].get("fara_legatura"):
            continue
        if not (x.get("text") or "").strip() or re.search(r"\b(let me|wait,)", x.get("text") or "", re.I):
            continue
        used.add(k)
        e = idx[k]
        html_ = line_html(e, matcher, _line_emoji(x.get("emoji"), e), x.get("subiect"), x.get("text"), bool(x.get("citat")))
        e["par"] = html_
        lines.append({"html": html_, "events": [e]})
    r = out.get("rav") or {}
    rav = None
    if all(isinstance(r.get(k), str) and r.get(k).strip() for k in ("riscuri", "amenintari", "vulnerabilitati")):
        rav = {k: onest_clean(r[k], 160) for k in ("riscuri", "amenintari", "vulnerabilitati")}
    return lines, rav


def lista_message(events, header, matcher, lines, rav=None, link_canal="", limit=None):
    """Mesajul în formatul „listă”: (antet), rândurile din listele oficiale, apoi câte un rând pe știre, (RAV), 🤝 link.
    Știrile pe care Claude nu le-a scris (sau toate, fără Claude) primesc rândul de rezervă, după importanță.
    Dacă nu încape, se lasă deoparte ultimele rânduri (rămân pe site)."""
    limit = limit or TG_VISIBLE_LIMIT
    news = [e for e in events if e["type"] == "news" and not e.get("quiet")]
    other = [e.get("line") or e["text"] for e in events if e["type"] != "news" and e.get("text")]
    lines = [x for x in lines if all(not e.get("quiet") for e in x["events"])]
    if not lines:
        lines = [{"html": line_fallback(e, matcher), "events": [e]}
                 for e in sorted(news, key=lambda e: -news_importance(e))]
    tail = ([rav_block(rav)] if rav else []) + ([f"🤝 {esc(link_canal)}"] if link_canal else [])

    def render(k):
        blocks = ([header] if header else []) + other + [x["html"] for x in lines[:k]] + tail
        return "\n\n".join(blocks)

    for k in range(len(lines), 0, -1):
        msg = render(k)
        if visible_len(msg) <= limit:
            return msg
    return render(min(1, len(lines)))


def monitor_message(events, header, footer, matcher, subjects, rav=None, limit=None, rest_line=False):
    """Mesajul în formatul „Monitor”: antet, modificările din listele oficiale, subiectele, Evaluare RAV, nota.
    Ținta: să încapă în legenda fotografiei (TG_CAPTION_LIMIT), ca imaginea și textul să fie un singur mesaj.
    Dacă nu încape, ultimele subiecte devin „… și încă N noutăți pe site”; RAV rămâne (ca în model)."""
    limit = limit or TG_CAPTION_LIMIT
    news = [e for e in events if e["type"] == "news" and not e.get("quiet")]
    other = [e["text"] for e in events if e["type"] != "news" and e.get("text")]
    subjects = [s for s in subjects if not says_no_link(s["html"])
                and all(not e.get("quiet") for e in s["events"])]
    if not subjects and news:
        subjects = subject_fallback(news, matcher)
    tail = rav_block(rav)

    def render(k, with_rav=True):
        blocks = list(other)
        blocks += [f"{s['emoji']} <b>{esc(s['titlu'])}</b>\n{s['html']}" for s in subjects[:k]]
        shown = {id(e) for s in subjects[:k] for e in s["events"]}
        left = sum(1 for e in news if id(e) not in shown)
        if left and rest_line:  # 11.12.2026: implicit fără „➕ Încă N noutăți” (modelul nu îl are); rămân pe site
            blocks.append(f"➕ <i>Încă {left} {'noutate' if left == 1 else 'noutăți'} pe site, în dosarele persoanelor.</i>")
        if tail and with_rav:
            blocks.append(tail)
        return header + "".join("\n\n" + b for b in blocks) + footer

    for with_rav in (True, False):
        for k in range(len(subjects), 0, -1):
            msg = render(k, with_rav)
            if visible_len(msg) <= limit:
                return msg
    msg = render(min(1, len(subjects)))  # nici un subiect nu încape în legendă: mesaj normal (sub 4096)
    return msg if visible_len(msg) <= TG_VISIBLE_LIMIT else render(min(1, len(subjects)), False)


def _alive(url):
    if not url or not url.startswith("http"):
        return url if url.startswith("file:") else ""
    if "news.google." in url:
        url = google_news_url(url)
        if "news.google." in url:
            return ""
    page = article_page(url, timeout=15)
    return url if page else ""


def ensure_sources(events):
    """Știrea se publică doar dacă pagina sursei răspunde. Dacă nu: altă publicație care a scris același lucru
    (sau sursa primară); dacă nici aceea nu răspunde, știrea rămâne doar în dosar (quiet="sursa").
    Întoarce câte au fost oprite."""
    if os.environ.get("MONITOR_NO_LINKCHECK"):
        return 0
    n = 0
    for e in events:
        it = e.get("item") or {}
        if e["type"] != "news" or e.get("quiet") or it.get("tg") or it.get("page_ok"):
            continue  # postările Telegram vin din pagina canalului citită chiar acum
        url = it.get("article") or it.get("link", "")
        if _alive(url):
            it["page_ok"] = True
            continue
        rec = e.get("rec") or {}
        alts = [(x.get("outlet", ""), x.get("link", "")) for x in rec.get("also_links", []) if x.get("link")]
        alts += [(domain(u), u) for u in it.get("primary", [])]
        for outlet, link in alts[:4]:
            ok = _alive(link)
            if ok:
                it.update({"article": ok, "outlet": outlet or domain(ok), "page_ok": True, "source_swapped": url})
                rec["also_links"] = [x for x in rec.get("also_links", []) if x.get("link") != link]
                it["primary"] = [u for u in it.get("primary", []) if u != link]
                break
        else:
            e["quiet"], e["stale"] = "sursa", "sursa nu răspunde și nu există alternativă"
            n += 1
    return n


def page_text(data, cfg):
    s = data.decode(cfg.get("encoding", "utf-8"), errors="replace")
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", s)
    if cfg.get("between"):
        a, b = cfg["between"]
        i = s.find(a)
        j = s.find(b, i + len(a)) if i >= 0 else -1
        if i >= 0:
            s = s[i:j if j > 0 else None]
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in s.splitlines()]
    ignore = [re.compile(x) for x in cfg.get("ignore_regex", [])]
    return [ln for ln in lines if len(ln) > 3 and not any(r.search(ln) for r in ignore)]


EURLEX_MARKERS = {"modified by": "Modificat prin", "corrected by": "Rectificat prin", "modificat de": "Modificat prin",
                  "rectificat de": "Rectificat prin", "completed by": "Completat prin", "completat de": "Completat prin"}
CELEX_RE = re.compile(r"\b(3\d{4}[A-Z]\d{4}(?:\(\d+\)|R\(\d+\))?)")


def eurlex_relations(lines):
    """Din pagina EUR-Lex a unui act păstrează doar tabelul „Modificat prin / Rectificat prin” (actul nou, ce schimbă,
    partea vizată, de la ce dată). Meniurile, limbile și textul actului nu mai contează la comparare."""
    out, cur = [], None
    for ln in lines:
        key = ln.strip().rstrip(":").lower()
        if key in EURLEX_MARKERS and not ln.strip().endswith(":"):
            if cur:
                out.append(cur)
            cur = [EURLEX_MARKERS[key]]
            continue
        if cur is None:
            continue
        if ln.strip().endswith(":") or len(cur) >= 5:  # alt tabel („Affected by case:” etc.): intrarea s-a încheiat
            out.append(cur)
            cur = None
            continue
        cur.append(ln.strip())
    if cur:
        out.append(cur)
    res = []
    for e in out:
        if len(e) >= 2 and CELEX_RE.match(e[1]):
            res.append(f"{e[0]} {e[1]}" + (": " + ", ".join(e[2:]) if len(e) > 2 else ""))
    return list(dict.fromkeys(res))


CELLAR_SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
CELLAR_RELATIONS = (("resource_legal_amends_resource_legal", "Modificat prin"),
                    ("resource_legal_corrects_resource_legal", "Rectificat prin"))


def cellar_relations(celex, fetch_fn=None):
    """Actele care modifică sau rectifică actul `celex`, din serviciul oficial al Oficiului pentru Publicații al UE
    (Cellar, SPARQL), făcut pentru acces automat. Înlocuiește citirea paginii EUR-Lex, blocată pentru roboți.
    Rânduri în același format ca eurlex_relations: „Modificat prin 32024R0739: 22/02/2024”."""
    fetch_fn = fetch_fn or fetch
    out = []
    for prop, label in CELLAR_RELATIONS:
        q = ("PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> PREFIX xsd: <http://www.w3.org/2001/XMLSchema#> "
             "SELECT DISTINCT ?celex ?date WHERE { ?target cdm:resource_legal_id_celex \"%s\"^^xsd:string . "
             "?act cdm:%s ?target . ?act cdm:resource_legal_id_celex ?celex . "
             "OPTIONAL { ?act cdm:work_date_document ?date } } ORDER BY ?date" % (celex, prop))
        url = CELLAR_SPARQL + "?" + urllib.parse.urlencode({"query": q, "format": "application/sparql-results+json"})
        data = json.loads(fetch_fn(url))
        for b in data["results"]["bindings"]:
            d = b.get("date", {}).get("value", "")
            d = "/".join(reversed(d.split("-"))) if d else ""
            out.append(f"{label} {b['celex']['value']}" + (f": {d}" if d else ""))
    return list(dict.fromkeys(out))


def run_page(src, matcher, state):
    if src.get("extract") == "cellar":
        lines = cellar_relations(src["celex"])
    else:
        lines = page_text(fetch(src["url"]), src)
    if src.get("extract") == "eurlex_relations":
        lines = eurlex_relations(lines)
    if len(lines) < src.get("min_lines", 0):
        # pagina e aproape goală: probabil se încarcă prin JavaScript sau adresa s-a schimbat
        raise RuntimeError(f"doar {len(lines)} rânduri de text (minim {src['min_lines']}); "
                           "pagina pare să nu se poată citi automat; instantaneul anterior a fost păstrat")
    key = "page:" + src["key"]
    prev = state.get(key)
    h = digest(lines)
    state[key] = {"hash": h, "lines": lines[-3000:], **({"extract": src["extract"]} if src.get("extract") else {})}
    if prev is None or not prev.get("lines") or prev.get("extract") != src.get("extract"):
        # prima citire reușită (sau alt mod de citire): doar instantaneu, nimic publicat
        return [], f"{len(lines)} rânduri (instantaneu inițial)"
    if prev["hash"] == h:
        return [], "fără schimbări"
    old = set(prev.get("lines", []))
    added = [ln for ln in lines if ln not in old]
    if len(added) > 60 and len(added) > len(lines) / 2:
        # aproape toată pagina „nouă”: s-a schimbat aspectul site-ului (meniuri, limbă), nu conținutul
        return [], f"aspectul paginii s-a schimbat ({len(added)} rânduri); instantaneu reînnoit, nimic publicat"
    if src.get("only_matching"):
        added = [ln for ln in added if matcher.in_text(ln)]
        if not added:
            return [], "schimbări fără persoane urmărite"
    hits = sorted({n for ln in added for n in matcher.in_text(ln)}, key=nkey)
    body = "\n".join("• " + CELEX_RE.sub(lambda m: f'<a href="https://eur-lex.europa.eu/legal-content/RO/TXT/?uri=CELEX:{m.group(1)}">{m.group(1)}</a>',
                                         esc(ln[:300])) for ln in added[:12])
    more = f"\n… și încă {len(added) - 12} rânduri" if len(added) > 12 else ""
    txt = (f"🔎 <b>Pagină actualizată: {esc(src['label'])}</b>\n"
           + (f"Menționează: <b>{esc(', '.join(matcher.name_of(n) for n in hits))}</b>\n" if hits else "")
           + (body + more if added else "(conținut modificat, fără rânduri noi)") + "\n"
           + f'<a href="{esc(src["url"])}">Deschide pagina</a>')
    return [{"type": "page", "persons": hits, "text": txt}], f"{len(added)} rânduri noi"


RUNNERS = {"sanctions_list": run_sanctions_list, "rss": run_rss, "page": run_page, "telegram": run_rss}


# ───────────────────────── știri: titluri, dubluri ─────────────────────────

# Presă de stat rusă (decizia utilizatoarei, 03.12.2026): rămâne în monitorizare, dar e marcată ca atare oriunde apare.
# Se recunoaște după numele publicației sau al canalului (fără diacritice, litere mici) ori după domeniul linkului.
STATE_MEDIA_NAMES = ("sputnik", "спутник", "ритм евразии", "ritm evrazii", "ritmeurasia", "риа новости", "ria novosti",
                     "ria ru", "тасс", "tass", "russia today", "rt на русском", "российская газета", "rossiiskaia gazeta",
                     "вести ru", "россия 24", "первый канал", "радио sputnik")  # nu „вести” singur: Вести.md e moldovenesc
STATE_MEDIA_DOMAINS = ("sputnik.md", "sputniknews", "sputnik-", "ritmeurasia.", "ria.ru", "tass.ru", "tass.com", "rt.com",
                       "russian.rt.com", "rg.ru", "vesti.ru", "1tv.ru", "smotrim.ru")
STATE_MEDIA_TG = ("sputnikmd", "sputnik_md", "sputnikmoldova", "md_sputnik", "rian_ru", "tass_agency", "rt_russian",
                  "ritmeurasia", "rgrunews", "vestiru24")
STATE_MEDIA_LABEL = "presă de stat rusă"


def state_media(outlet="", url=""):
    """Publicația sau canalul ține de presa de stat rusă?"""
    o = " " + norm(outlet).replace("telegram ", "") + " "
    if any(" " + norm(n) in o for n in STATE_MEDIA_NAMES):
        return True
    u = (url or "").lower()
    host = urllib.parse.urlparse(u).netloc
    if host.endswith("t.me"):
        parts = urllib.parse.urlparse(u).path.strip("/").split("/")
        ch = parts[1] if parts and parts[0] == "s" and len(parts) > 1 else (parts[0] if parts else "")
        return ch.lower() in STATE_MEDIA_TG or any(k in ch.lower() for k in ("sputnik", "ritmeurasia"))
    return any(d in host for d in STATE_MEDIA_DOMAINS)


def sm_tag(outlet="", url=""):
    return f" <i>({STATE_MEDIA_LABEL})</i>" if state_media(outlet, url) else ""


# Calificarea surselor A1–A5 (cerută de utilizatoare 04.12.2026): lista e în site/continut/niveluri_surse.json.
# A1 oficial · A2 presă independentă · A3 alt site de știri · A4 propagandă · A5 Telegram neconfirmat.
NIVELURI = os.path.join(HERE, "site", "continut", "niveluri_surse.json")
_NIV = None


def _niv_cfg():
    global _NIV
    if _NIV is None:
        c = load_json(NIVELURI, {}) or {}
        dom, names = {}, []
        for lvl, lst in (c.get("domenii") or {}).items():
            for d in lst:
                d = d.strip()
                if "." in d and " " not in d:
                    dom[d.lower().removeprefix("www.")] = lvl
                elif d:
                    names.append((" " + norm(d) + " ", lvl))
        tg = {h.lower(): lvl for lvl, lst in (c.get("telegram") or {}).items() for h in lst}
        own = {}
        for pid, rec in (load_json(CONTURI, {}) or {}).items():
            if not pid.startswith("_"):
                for a in rec.get("conturi", []):
                    h = tg_handle(a.get("url"))
                    if h and a.get("verificare") in ("confirmat", "probabil"):
                        own[h.lower()] = (c.get("canale_proprii") or {}).get(a["verificare"])
        _NIV = {"cfg": c, "dom": dom, "names": names, "tg": tg, "own": own,
                "suf": [s.lower() for s in c.get("sufixe_oficiale", [])]}
    return _NIV


def source_level(outlet="", url=""):
    """Nivelul sursei (A1–A5) după canalul Telegram, domeniul linkului sau numele publicației."""
    n = _niv_cfg()
    c = n["cfg"]
    u = (url or "").strip()
    pu = urllib.parse.urlparse(u.lower())
    host = pu.netloc.split("@")[-1].split(":")[0].removeprefix("www.")
    if host in ("t.me", "telegram.me") or (outlet or "").startswith("Telegram"):
        parts = urllib.parse.urlparse(u).path.strip("/").split("/")
        ch = (parts[1] if parts and parts[0] == "s" and len(parts) > 1 else (parts[0] if parts else "")).lower()
        if state_media(outlet, url):
            return "A4"
        return n["tg"].get(ch) or n["own"].get(ch) or c.get("implicit_telegram", "A5")
    if state_media(outlet, url):
        return "A4"
    best = ""
    for d, lvl in n["dom"].items():
        if (host == d or host.endswith("." + d)) and len(d) > len(best):
            best = d
    if best:
        return n["dom"][best]
    if host and any(host.endswith(s) or host == s.lstrip(".") for s in n["suf"]):
        return "A1"
    o = " " + norm(outlet) + " "
    for nm, lvl in n["names"]:
        if nm in o:
            return lvl
    return c.get("implicit_site", "A3")


def level_name(lvl):
    return ((_niv_cfg()["cfg"].get("niveluri") or {}).get(lvl) or {}).get("nume", "")


def src_tags(outlet="", url=""):
    return sm_tag(outlet, url) + lvl_tag(outlet, url)


def lvl_tag(outlet="", url=""):
    """Nivelul sursei NU se mai afișează în canal (cerut de utilizatoare 07.12.2026).
    Rămâne pe site (Trend, legendă, Excel) și la butoanele A1–A5 din canalul de ciorne."""
    return ""


def source_outlet(title):
    """Google News adaugă „ - Publicația” la finalul titlului."""
    m = re.search(r"\s[-–—]\s([^-–—]{2,60})$", title or "")
    return m.group(1).strip() if m else ""


def clean_title(title):
    return re.sub(r"\s[-–—]\s[^-–—]{2,60}$", "", title or "").strip()


def domain(u):
    return urllib.parse.urlparse(u).netloc.replace("www.", "")


STOP_TOKENS = set("""a al ale am ar au ca ce cu de din dupa după e el ea este fi fost in în la le lui mai nu o pe pentru prin sa să se si și sub un una care sunt
va vor despre peste fara fără catre către iar sau ori ii îi isi își a fost the of and to in for on at и в на с по за не что как от до из к о об""".split())


def title_tokens(title):
    return {t for t in norm(clean_title(title)).split() if len(t) > 2 and t not in STOP_TOKENS}


def similar(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return max(inter / len(a | b), inter / min(len(a), len(b)) * 0.85)


_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                ["a", "b", "v", "g", "d", "e", "e", "j", "z", "i", "i", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
                 "f", "h", "t", "ch", "s", "s", "", "i", "", "e", "iu", "ia"]))
EVENT_STOP = {"video", "foto", "live", "update", "breaking", "exclusiv", "declara", "spune", "afirma", "anunta"}
EVENT_STOP = {w[:5] for w in EVENT_STOP} | {w[:5] for w in STOP_TOKENS}
# aceleași noțiuni în română și rusă (după transliterare și scrierea simplificată din event_tokens):
# rădăcina cuvântului → noțiunea comună, ca „cartea” și „книгу” să fie același cuvânt-cheie
CONCEPTS = {
    "#carte": ("karte", "karti", "knig"), "#prezinta": ("prezen", "predst", "prezin"),
    "#localitate": ("lokali", "naselen", "punkt", "sate", "satel", "orase", "goroda"),
    "#tara": ("tara", "tarii", "strana", "strani", "stranu"), "#activitate": ("aktivi", "deiate"),
    "#retinut": ("retin", "zader", "arest"), "#condamnat": ("kondam", "osujd", "osuj", "prigov", "senti"),
    "#extradare": ("ekstra",), "#judecata": ("sud", "sudom", "sude", "suda", "instan", "judek", "kurte"),
    "#alegeri": ("alege", "vibor", "skrut"), "#perchezitie": ("perke", "perche", "obisk"),
    "#avere": ("avere", "averi", "imush", "aktiv"), "#dosar": ("dosar", "delo"),
    "#lansare": ("lansa",), "#declaratie": ("dekla", "zaiav"), "#sanctiuni": ("sankt",),
}
_CONCEPT_OF = sorted(((stem, c) for c, stems in CONCEPTS.items() for stem in stems), key=lambda x: -len(x[0]))
# noțiuni rare: aceeași persoană + aceeași zi + una dintre ele = același subiect, chiar dacă restul titlului diferă
STRONG_CONCEPTS = {"#carte", "#retinut", "#condamnat", "#extradare", "#perchezitie"}
PERSON_TOKENS = {}  # persoană (număr sau nume) → cuvintele din numele ei; completat în main()


NAME_FIX = {"Gutsul": "Guțul", "Gutul": "Guțul", "Furtune": "Furtună", "Furtuna": "Furtună", "Leanca": "Leancă",
            # „Лянке” (fără э) tradus automat: „Iurie Lianke” (știrea СП din 08.12.2026)
            "Lianke": "Leancă", "Lyanke": "Leancă", "Leanke": "Leancă",
            "Chisinau": "Chișinău", "Kishinev": "Chișinău", "Gagauzia": "Găgăuzia", "Tiraspol": "Tiraspol"}


def set_name_fix(persons):
    """Grafia românească a numelor după traducerea automată (Shor → Șor), din variantele latine ale persoanelor."""
    import difflib
    ro_tokens = {t for p in persons for t in p["name"].split()}
    simple = lambda w: norm(w).replace("k", "c").replace("y", "i").replace("sh", "s").replace("kh", "h")  # noqa: E731
    for p in persons:
        if p.get("organizatie"):  # „Adunării Populare” nu e o grafie a lui „Adunarea Populară”: fără corecturi de nume
            continue
        ro = p["name"].split()
        for v in p.get("variants", []):
            parts = v.split()
            if len(parts) == len(ro) and not is_cyrillic(v):
                for a, b in zip(parts, ro):
                    # doar grafii ale aceluiași nume (Shor/Șor), nu alt nume (Dmitri ≠ Dumitru, nume de domnișoară)
                    if (a != b and len(a) > 3 and a not in ro_tokens
                            and difflib.SequenceMatcher(None, simple(a), simple(b)).ratio() >= 0.75):
                        NAME_FIX.setdefault(a, b)


def fix_names(text):
    return re.sub(r"\b(" + "|".join(map(re.escape, sorted(NAME_FIX, key=len, reverse=True))) + r")\b",
                  lambda m: NAME_FIX[m.group(1)], text) if NAME_FIX else text


def set_name_tokens(persons):
    """Numele persoanei comune nu contează la compararea evenimentelor (persoana se compară separat);
    numele altor persoane din titlu contează (ex. „Lozovan” în ambele titluri)."""
    PERSON_TOKENS.clear()
    set_name_fix(persons)
    for p in persons:
        toks = set()
        for v in p.get("variants", []) + p.get("surnames", []):
            toks |= event_tokens(v)
        PERSON_TOKENS[p["n"]] = PERSON_TOKENS[p["name"]] = toks


def event_tokens(title):
    """Amprenta unei știri, comparabilă între limbi: transliterare din chirilică, scriere fonetică simplificată
    (c→k, kh→h, y→i), primele 5 litere ale fiecărui cuvânt, fără cuvinte de legătură."""
    t = norm(clean_title(title))
    t = "".join(_CYR.get(ch, ch) for ch in t)
    t = t.replace("kh", "h").replace("c", "k").replace("y", "i").replace("w", "v").replace("q", "k").replace("x", "ks")
    out = set()
    for w in t.split():
        concept = next((c for stem, c in _CONCEPT_OF if w.startswith(stem) and (len(stem) > 3 or w == stem
                                                                                 or len(w) <= len(stem) + 2)), None)
        if concept:
            out.add(concept)
            continue
        if len(w) <= 3 or w.isdigit():
            continue
        k = w[:5]
        if k in EVENT_STOP:
            continue
        out.add(k)
    return out


def same_event(a_tokens, b_tokens, a_persons, b_persons, hours=None):
    """Același eveniment: cel puțin o persoană urmărită comună și titluri care spun același lucru
    (cel puțin 3 cuvinte-cheie comune sau jumătate din cuvintele titlului mai scurt), în orice limbă."""
    shared = set(a_persons) & set(b_persons)
    if not shared:
        return False
    names = set().union(*(PERSON_TOKENS.get(n, set()) for n in shared))
    a, b = set(a_tokens) - names, set(b_tokens) - names
    if not a or not b:
        return False
    common = len(a & b)
    if hours is not None and hours <= 24 and a & b & STRONG_CONCEPTS:
        return True  # ex. „Vlah își va prezenta cartea” și „Vlah a lansat cartea «Direct în Inimă»”
    return common >= 3 or (common >= 1 and common / min(len(a), len(b)) >= 0.5)


def find_duplicate(state, it, pub, days=14, threshold=0.55, hits=(), event_hours=48):
    """Aceeași știre preluată de mai multe publicații (și în altă limbă) sau reapărută în zilele următoare."""
    toks = title_tokens(it["title"])
    ev = event_tokens(it["title"])
    link = it.get("link")
    now = dt.datetime.now(dt.timezone.utc)
    limit = (now - dt.timedelta(days=days)).isoformat()
    when = pub or now
    for r in state.get("recent_news", []):
        if r.get("ts", "") < limit:
            continue
        if link and link == r.get("link"):
            return r
        if similar(toks, set(r.get("tokens", []))) >= threshold:
            return r
        try:
            hours = abs(when - dt.datetime.fromisoformat(r["ts"])).total_seconds() / 3600
        except (KeyError, ValueError, TypeError):
            hours = None
        if (hours is not None and it.get("tg") and r.get("tg") and set(hits) & set(r.get("persons", []))
                and chan_key(it.get("outlet")) == chan_key(r.get("outlet"))
                and (hours <= 0.5 or (hours <= 24 and similar(toks, set(r.get("tokens", []))) >= 0.3))):
            # același canal (ex. Canal5 și Канал5), aceeași persoană: versiunea în altă limbă, chiar la altă oră
            return r
        if it.get("tg_owner"):
            # postarea de pe canalul propriu al persoanei e declarația ei: nu o comparăm „pe eveniment” cu presa
            # (03.12: „Regimul Sandu… guvernul… Găgăuziei” de pe canalul Guțul era luat drept „Dodon îi cere Maiei Sandu
            # grațierea fostei guvernatoare a Găgăuziei” și se pierdea, inclusiv din dosar)
            continue
        if hours is not None and hours <= event_hours and same_event(ev, event_tokens(r.get("title", "")), hits,
                                                                    r.get("persons", []), hours):
            return r
    return None


def chan_key(outlet):
    """Numele canalului scris la fel în română și rusă: „Canal5” și „Канал5” → „kanal5”."""
    t = norm((outlet or "").replace("Telegram · ", ""))
    t = "".join(_CYR.get(ch, ch) for ch in t).replace("c", "k").replace("y", "i")
    return re.sub(r"[^a-z0-9]", "", t)


def remember_news(state, it, hits, pub):
    rec = {"tokens": sorted(title_tokens(it["title"])), "link": it.get("link"), "title": clean_title(it["title"]),
           "outlet": it.get("outlet") or source_outlet(it["title"]), "persons": hits,
           "ts": (pub or dt.datetime.now(dt.timezone.utc)).isoformat(), **({"tg": True} if it.get("tg") else {}),
           **({"translated": True} if it.get("translated") else {})}
    lst = state.setdefault("recent_news", [])
    lst.append(rec)
    state["recent_news"] = lst[-3000:]
    return rec


# ───────────────────────── sursa primară ─────────────────────────

PRIMARY_DOMAINS = [
    "eur-lex.europa.eu", "consilium.europa.eu", "europa.eu", "curia.europa.eu", "ofac.treasury.gov", "treasury.gov",
    "home.treasury.gov", "gov.uk", "canada.ca", "international.gc.ca", "gazette.gc.ca", "admin.ch", "seco.admin.ch",
    "gov.md", "legis.md", "monitorul.gov.md", "procuratura.md", "pa.md", "csj.md", "instante.justice.md",
    "constcourt.md", "cec.md", "sis.md", "mai.gov.md", "cna.md", "spcsb.cna.md", "sfs.md", "bnm.md", "justice.gov.md",
    "parlament.md", "presedinte.md", "stopfals.md", "cusens.md", "rise.md", "zdg.md", "anticoruptie.md",
]


OFFICIAL_DOMAINS = PRIMARY_DOMAINS[:PRIMARY_DOMAINS.index("stopfals.md")]


def google_news_url(link, timeout=15):
    """Transformă linkul de redirecționare Google News în adresa reală a articolului."""
    m = re.search(r"news\.google\.com/(?:rss/)?articles/([^?/#]+)", link or "")
    if not m:
        return link
    gid = m.group(1)
    try:  # format vechi: adresa e codificată direct în identificator
        import base64
        raw = base64.urlsafe_b64decode(gid + "=" * (-len(gid) % 4))
        u = re.search(rb"https?://[\x21-\x7e]+", raw)
        if u and b"news.google" not in u.group(0):
            return u.group(0).decode("ascii", "ignore")
    except Exception:  # noqa: BLE001
        pass
    try:  # format nou: semnătură din pagină + apel batchexecute
        sg = ts = None
        for page_url in (f"https://news.google.com/rss/articles/{gid}", f"https://news.google.com/articles/{gid}"):
            try:
                page = fetch(page_url, timeout=timeout, retries=1).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                continue
            m_sg = re.search(r'data-n-a-sg="([^"]+)"', page)
            m_ts = re.search(r'data-n-a-ts="([^"]+)"', page)
            if m_sg and m_ts:
                sg, ts = m_sg.group(1), m_ts.group(1)
                break
        if not sg:
            return link
        inner = json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None,
                                            None, None, 0, 1], "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
                            gid, int(ts), sg])
        body = urllib.parse.urlencode({"f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])}).encode()
        req = urllib.request.Request("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=body,
                                     headers={"User-Agent": UA,
                                              "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode("utf-8", "replace")
        u = re.search(r'\\"garturlres\\",\\"(https?://[^\\"]+)', txt)
        if u:
            return u.group(1).encode().decode("unicode_escape")
    except Exception:  # noqa: BLE001
        pass
    finally:
        time.sleep(0.7)  # fără grabă, ca Google să nu blocheze cererile
    return link


def article_page(article_url, timeout=20):
    """Textul paginii articolului ("" dacă nu se poate citi)."""
    if not article_url or "news.google.com" in article_url:
        return ""
    try:
        return fetch(article_url, timeout=timeout, retries=1)[:3_000_000].decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


_SITE_FEEDS = {}  # domeniu → [(adresa fără parametri, data)] din fluxul RSS al publicației, o dată pe rulare


def _bare(u):
    return re.sub(r"[?#].*$", "", u or "").rstrip("/").lower()


def feed_date(article_url):
    """Rezervă când pagina articolului nu se poate citi: data articolului din fluxul RSS al publicației
    (/feed/, /rss). Fluxul are doar articolele recente; dacă articolul nu e acolo, întoarce None."""
    d = domain(article_url)
    if not d or "news.google" in d:
        return None
    if d not in _SITE_FEEDS:
        _SITE_FEEDS[d] = []
        base = re.match(r"https?://[^/]+", article_url).group(0)
        for path in ("/feed/", "/rss", "/ro/rss", "/rss.xml"):
            try:
                items = parse_feed(fetch(base + path, timeout=20, retries=1))
            except Exception:  # noqa: BLE001
                continue
            _SITE_FEEDS[d] = [(_bare(i["link"]), parse_date(i["date"])) for i in items if i.get("link")]
            if _SITE_FEEDS[d]:
                break
    want = _bare(article_url)
    return next((when for link, when in _SITE_FEEDS[d] if link == want and when), None)


# Data reală a publicării, din pagina articolului (nu data din Google News: Google readuce uneori articole
# vechi de luni sau ani cu dată nouă, ca în postarea din 04.12.2026 de la 7:15). Doar data PUBLICĂRII,
# nu a modificării (dateModified), fiindcă un articol vechi actualizat rămâne o știre veche.
_PUB_KEYS = r"(?:article:published_time|og:published_time|og:article:published_time|datePublished|date_published|" \
            r"pubdate|publishdate|publish[-_]date|publication_date|parsely-pub-date|sailthru\.date|dc\.date\.issued|dcterms\.created)"
_PUB_META = [
    re.compile(r'<meta[^>]+(?:property|name|itemprop)\s*=\s*["\']' + _PUB_KEYS + r'["\'][^>]*?content\s*=\s*["\']([^"\']+)', re.I),
    re.compile(r'<meta[^>]+content\s*=\s*["\']([^"\']+)["\'][^>]*?(?:property|name|itemprop)\s*=\s*["\']' + _PUB_KEYS + r'["\']', re.I),
    re.compile(r'"datePublished"\s*:\s*"([^"]+)"'),
    re.compile(r'<time[^>]+itemprop\s*=\s*["\']datePublished["\'][^>]*datetime\s*=\s*["\']([^"\']+)', re.I),
    re.compile(r'<time[^>]+datetime\s*=\s*["\']([^"\']+)["\'][^>]*itemprop\s*=\s*["\']datePublished', re.I),
]
_URL_DATE = re.compile(r"/(20\d\d)[/-](0[1-9]|1[0-2])[/-](0[1-9]|[12]\d|3[01])(?:/|-|$)")


def article_date(page, url=""):
    """Data publicării articolului (datetime UTC) din etichetele paginii sau din adresă; None dacă nu se știe."""
    now = dt.datetime.now(dt.timezone.utc)
    for rx in _PUB_META:
        for v in rx.findall(page or "")[:3]:
            v = html.unescape(v).strip()
            d = parse_date(v) or parse_date(v.replace(" ", "T", 1))
            if d and d.year >= 1995 and d <= now + dt.timedelta(days=1):
                return d
    # fără etichete (ex. ava.md): prima dată afișată imediat după titlul <h1> al articolului
    h1 = re.search(r"<h1[\s>]", page or "", re.I)
    if h1:
        near = page[h1.start():h1.start() + 6000]
        t = re.search(r'<time[^>]+datetime\s*=\s*["\']([^"\']+)', near, re.I)
        d = parse_date(html.unescape(t.group(1)).strip()) if t else None
        if d and d.year >= 1995 and d <= now + dt.timedelta(days=1):
            return d
        v = re.search(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](20\d\d)(?!\d)", re.sub(r"<[^>]+>", " ", near))
        if v:
            try:
                d = dt.datetime(int(v.group(3)), int(v.group(2)), int(v.group(1)), 12, tzinfo=dt.timezone.utc)
                if d <= now + dt.timedelta(days=1):
                    return d
            except ValueError:
                pass
        # dată relativă sub titlu (ex. moldpres.md: „Acum 10 ore”; în rusă „10 часов назад”)
        txt = norm(re.sub(r"<[^>]+>", " ", near))
        r = (re.search(r"\bacum (\d+|o|un) (minut|ora|ore|zi|zile)\b", txt)
             or re.search(r"\b(\d+) (минут|час|дн|ден)\w* назад", txt))
        if r:
            k = 1 if r.group(1) in ("o", "un") else int(r.group(1))
            unit = r.group(2)
            hours = k / 60 if unit.startswith(("minut", "минут")) else k * 24 if unit.startswith(("zi", "дн", "ден")) else k
            return now - dt.timedelta(hours=hours)
    m = _URL_DATE.search(url or "")
    if m:
        try:
            return dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 12, tzinfo=dt.timezone.utc)
        except ValueError:
            return None
    return None


def find_primary(article_url, timeout=20, page=None):
    """Caută în textul articolului trimiterile către documente oficiale (sursa primară)."""
    if not article_url or "news.google.com" in article_url:
        return []
    if any(domain(article_url).endswith(d) for d in OFFICIAL_DOMAINS):
        return [article_url]  # articolul însuși e o sursă oficială
    if page is None:
        page = article_page(article_url, timeout)
    if not page:
        return []
    found = []
    for u in re.findall(r'href="(https?://[^"#]+)"', page):
        u = html.unescape(u)
        d = domain(u)
        if d == domain(article_url) or any(x in u for x in ("facebook.", "twitter.", "t.me/", "/share", "/tag/")):
            continue
        if any(d == pd or d.endswith("." + pd) for pd in PRIMARY_DOMAINS) and u not in found:
            found.append(u)
    # documentele oficiale înaintea altor publicații de verificare
    found.sort(key=lambda u: next((i for i, pd in enumerate(PRIMARY_DOMAINS) if domain(u).endswith(pd)), 99))
    return found[:3]


def enrich_primary(events, limit=25):
    n = 0
    for e in events:
        if e["type"] != "news" or n >= limit:
            continue
        it = e["item"]
        it["article"] = google_news_url(it["link"])
        page = article_page(it["article"])
        it["primary"] = find_primary(it["article"], page=page)
        real = article_date(page, it["article"]) or feed_date(it["article"])
        it["page_ok"] = bool(page)
        it["desc"] = meta_description(page)
        if it.get("prin_cautare"):
            it["corp"] = " ".join((h1_text(page), it["desc"], article_body(page)))
        if real:
            it["real_pub"] = real.isoformat()
        n += 1


def stale_reason(it, max_hours, now=None):
    """De ce NU se publică în canal o știre (sau "" dacă e din ultimele `max_hours` ore).
    Contează data reală din pagina articolului; dacă nu se poate afla, data din flux."""
    now = now or dt.datetime.now(dt.timezone.utc)
    real = parse_date(it.get("real_pub") or "")
    feed = parse_date(it.get("pub") or "")
    when = real or feed
    if when and now - when > dt.timedelta(hours=max_hours):
        return f"publicată {when.astimezone(TZ).strftime('%d.%m.%Y')}" + ("" if real else " (data din flux)")
    if not real and "news.google." in (it.get("link") or ""):
        # 04.12.2026: data din Google News nu e de încredere (readuce articole vechi cu dată nouă). Fără data
        # reală din pagina articolului sau din fluxul publicației, știrea nu intră în canal, doar în dosar
        return "dată neverificată" + ("" if it.get("page_ok") else " (pagina articolului nu s-a putut citi)")
    return ""


def mark_stale(events, max_hours):
    """Știrile vechi (publicate de fapt înainte de ultimele `max_hours` ore) nu mai ajung în canal:
    rămân doar în dosarul persoanei, cu data reală. Întoarce câte au fost oprite."""
    n = 0
    for e in events:
        if e["type"] != "news" or e.get("quiet") not in (False, None, "descoperit"):
            continue
        why = stale_reason(e["item"], max_hours)
        if why:
            e["quiet"], e["stale"] = "vechi", why
            n += 1
        if e["item"].get("real_pub"):
            e["item"]["pub"] = e["item"]["real_pub"]  # în dosar și pe site: data reală a articolului
    return n


# ───────────────────────── dosarul de mențiuni al fiecărei persoane ─────────────────────────

def person_id(matcher, n):
    p = next((p for p in matcher.persons if p["n"] == n), None)
    return (p or {}).get("id") or f"{n}"


def record_mentions(events, matcher):
    """Adaugă fiecare noutate în data/mentiuni/<persoana>.json și regenerează fișa .md a persoanei."""
    os.makedirs(os.path.join(DATA, "mentiuni"), exist_ok=True)
    touched = set()
    for e in events:
        if e["type"] not in ("news", "list") or not e.get("persons") or e.get("quiet") == "identitate":
            continue  # 11.12.2026: identitatea neconfirmată în liste nu intră în dosar până la verificare
        it = e["item"]
        for n in e["persons"]:
            pid = person_id(matcher, n)
            path = os.path.join(DATA, "mentiuni", pid + ".json")
            lst = load_json(path, [])
            day = it.get("pub", "")[:10]
            if any(x.get("link") in (it.get("link"), it.get("article")) or
                   (x.get("titlu") == clean_title(it["title"]) and x.get("data") == day) for x in lst):
                continue
            lst.append({"data": it.get("pub", "")[:10], "tip": "sanctiune" if e["type"] == "list" else ("telegram" if it.get("tg") else "stire"),
                        "titlu": clean_title(it["title"]), "link": it.get("article") or it.get("link"),
                        "publicatie": it.get("outlet") or source_outlet(it["title"]),
                        "sursa_primara": it.get("primary", []), "alte_publicatii": [],
                        "persoane": [matcher.name_of(x) for x in e["persons"]], "title": it["title"],
                        **({"neverificat": True} if it.get("tg") else {}),
                        **({"prin_cautare": True} if it.get("mentiune_verificata") else {}),
                        **({"interes_national": it["sna"]} if it.get("sna") else {}),
                        **({"titlu_original": clean_title(it["title_orig"])} if it.get("title_orig") else {})})
            lst.sort(key=lambda x: x["data"], reverse=True)
            save_json(path, lst)
            touched.add((pid, n))
    for pid, n in touched:
        write_mentions_md(pid, matcher.name_of(n), load_json(os.path.join(DATA, "mentiuni", pid + ".json"), []))


def translate_mentions(state, matcher, limit=25):
    """Dosarele (și site-ul) doar în română: titlurile vechi în rusă/engleză sunt traduse treptat, câte `limit` pe rulare;
    originalul rămâne în „titlu_original”. Întoarce câte au fost traduse.
    05.12.2026: se iau întâi cele mai vechi titluri din TOATE dosarele (înainte, ordinea alfabetică a fișierelor
    consuma tot bugetul pe 01–31, iar dosarele A0x/O0x rămâneau în rusă); un titlu care nu se poate traduce
    (de ex. e deja în română, fără diacritice) e încercat de cel mult 3 ori, ca să nu blocheze coada."""
    folder = os.path.join(DATA, "mentiuni")
    if not os.path.isdir(folder) or os.environ.get("MONITOR_NO_TRANSLATE"):
        return 0
    files, todo = {}, []
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".json"):
            continue
        lst = load_json(os.path.join(folder, f), [])
        files[f] = [lst, False]
        for x in lst:
            if x.get("titlu_original") and looks_cut(x.get("titlu", ""), x["titlu_original"]):
                # traducere tăiată dintr-o rulare anterioară: revine titlul original și se traduce din nou
                x["titlu"] = x.pop("titlu_original")
                files[f][1] = True
            # 08.12.2026: un titlu în chirilică are sigur nevoie de traducere: după 3 eșecuri trecătoare (Google/Haiku)
            # rămânea definitiv în rusă (ex. Canal5 despre Plahotniuc, 07.12). Limita mică rămâne doar pentru
            # titlurile fără chirilică (de obicei deja în română, fără diacritice).
            cap = TR_MAX_CYR if is_cyrillic(x.get("titlu", "")) else 3
            if x.get("titlu_original") or x.get("tr_incercari", 0) >= cap or not needs_ro(x.get("titlu", "")):
                continue
            todo.append((str(x.get("data", "")), f, x))
    todo.sort(key=lambda t: t[0])
    done = 0
    for _, f, x in todo[:limit]:
        if _TR_COUNT[0] >= TR_PER_RUN:
            break  # limita de traduceri a rulării: restul rămân pentru rularea următoare, fără să fie numărate
        ro = to_ro(state, x["titlu"])
        if ro:
            x["titlu_original"], x["titlu"] = x["titlu"], ro
            x.pop("tr_incercari", None)
            done += 1
        else:
            x["tr_incercari"] = x.get("tr_incercari", 0) + 1
        files[f][1] = True
    for f, (lst, changed) in files.items():
        if changed:
            save_json(os.path.join(folder, f), lst)
            pid = f[:-5]
            name = next((p["name"] for p in matcher.persons if person_id(matcher, p["n"]) == pid), pid)
            write_mentions_md(pid, name, lst)
    return done


def repair_links(limit=40):
    """Înlocuiește treptat, în dosarele de mențiuni, linkurile news.google.com cu adresa reală a articolului
    și caută sursa primară. Fiecare link e încercat de cel mult 3 ori (la rulări diferite).
    Întoarce (reparate, încercate)."""
    folder = os.path.join(DATA, "mentiuni")
    if not os.path.isdir(folder) or limit <= 0:
        return 0, 0
    fixed = tried = 0
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".json") or tried >= limit:
            continue
        path = os.path.join(folder, f)
        lst = load_json(path, [])
        changed = False
        for x in lst:
            if tried >= limit:
                break
            if "news.google." not in (x.get("link") or "") or x.get("incercari", 0) >= 3:
                continue
            tried += 1
            real = google_news_url(x["link"])
            if "news.google." in real:
                x["incercari"] = x.get("incercari", 0) + 1
            else:
                x["link_google"], x["link"] = x["link"], real
                x.pop("incercari", None)
                if not x.get("sursa_primara"):
                    x["sursa_primara"] = find_primary(real)
                fixed += 1
            changed = True
        if changed:
            save_json(path, lst)
            name = next((n for y in lst for n in y.get("persoane", [])[:1]), f[:-5])
            write_mentions_md(f[:-5], mention_owner(f[:-5]) or name, lst)
    return fixed, tried


def repaired_links():
    """{link news.google.com: adresa reală} din dosarele de mențiuni, pentru linkurile deja reparate."""
    folder = os.path.join(DATA, "mentiuni")
    out = {}
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if f.endswith(".json"):
            for x in load_json(os.path.join(folder, f), []):
                if x.get("link_google") and "news.google." not in (x.get("link") or "news.google."):
                    out[x["link_google"]] = x["link"]
    return out


def swap_links(text, links):
    """Înlocuiește în text linkurile Google News cu adresele reale, unde sunt cunoscute."""
    if not links or "news.google." not in text:
        return text
    return re.sub(r'https://news\.google\.com/[^\s"\)<]+',
                  lambda m: links.get(html.unescape(m.group(0)), links.get(m.group(0), m.group(0))), text)


def clean_mentions(matcher):
    """Curăță dosarele de mențiuni: scoate știrile care nu mai trec de regulile de potrivire (ex. „Rothenburg ob der
    Tauber”, o altă „Alina Juc” din Belarus) și dublurile (aceeași știre, aceeași zi). Întoarce numărul de rânduri scoase."""
    folder = os.path.join(DATA, "mentiuni")
    if not os.path.isdir(folder):
        return 0
    by_id = {p.get("id"): p["n"] for p in matcher.persons}
    removed = 0
    for f in sorted(os.listdir(folder)):
        if not f.endswith(".json"):
            continue
        pid = f[:-5]
        n = by_id.get(pid)
        if n is None:
            continue
        path = os.path.join(folder, f)
        lst = load_json(path, [])
        keep, seen = [], set()
        for x in lst:
            key = (x.get("titlu"), x.get("data"))
            if key in seen:
                continue
            if x.get("tip") == "stire" and not x.get("prin_cautare") and n not in matcher.in_text((x.get("title") or x.get("titlu", "")) + " "
                                                                     + (x.get("publicatie") or "")):
                continue
            seen.add(key)
            keep.append(x)
        if len(keep) != len(lst):
            removed += len(lst) - len(keep)
            save_json(path, keep)
            write_mentions_md(pid, matcher.name_of(n), keep)
    return removed


def mention_owner(pid):
    """Numele persoanei după identificatorul dosarului (din data/persons/<id>.json)."""
    return load_json(os.path.join(DATA, "persons", pid + ".json"), {}).get("name")


def write_mentions_md(pid, name, lst):
    lines = [f"# Mențiuni monitorizate: {name}", "",
             f"Actualizat automat: {local().strftime('%d.%m.%Y %H:%M')}. Mențiunea într-o sursă nu înseamnă confirmare;"
             " persoanele fără condamnare definitivă sunt prezumate nevinovate.", "",
             "| Data | Tip | Titlu | Publicația | Sursa primară |", "|---|---|---|---|---|"]
    for x in lst:
        prim = " ".join(f"[{domain(u)}]({u})" for u in x.get("sursa_primara", [])) or "—"
        t = x["titlu"].replace("|", "/")
        lines.append(f"| {x['data']} | {x['tip']}{' (neverificat)' if x.get('neverificat') else ''} | [{t}]({x['link']}) | {x.get('publicatie', '')} | {prim} |")
    with open(os.path.join(DATA, "mentiuni", pid + ".md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ───────────────────────── extinderea automată a monitorizării ─────────────────────────

NAME_RE = re.compile(r"\b([A-ZȘȚĂÂÎ][a-zșțăâîşţ]{2,}(?:-[A-ZȘȚ][a-zșțăâî]+)?)\s+([A-ZȘȚĂÂÎ][a-zșțăâîşţ]{2,}|[A-ZȘȚĂÂÎ]{3,})\b"
                     r"|\b([А-ЯЁ][а-яё]{2,})\s+([А-ЯЁ][а-яё]{2,})\b")
NOT_NAMES = set(norm("""Republica Moldova Moldovei Uniunea Europeana Europene Curtea Apel Suprema Justitie Constitutionala Consiliul
Partidul Partidului Blocul Victorie Pobeda Ministerul Procuratura Anticoruptie Generala Gagauzia Gagauziei Chisinau Comrat Balti
Rusia Rusiei Ucraina Ucrainei Romania Romaniei Banca Nationala Centru Statele Unite Marea Britanie Regatul Unit Canada Elvetia
Primul Accent Evrazia Sansa Renastere Moldova Mare Inima Alternativa Salvare Fortei Forta Comisia Situatii Exceptionale Serviciul
Fiscal Stat Informatii Securitate Politia Frontiera Agentia Servicii Publice Parlamentul Guvernul Presedintele Premierul
Fostul Fosta Liderul Lidera Deputatul Deputata Primarul Bascanul Bascana Procurorul Judecatorul Avocatul Ministrul Directorul
Moscova Kremlin Kremlinul Bruxelles Bucuresti Kiev Kievul Tiraspol Transnistria Stark Industries Telegram Facebook TikTok
Cine Ce Cum Unde Cand Cand De Dupa Inainte Iata Noi Noua Nou Breaking Video Foto Live Update Ziarul Garda Sens StopFals
Молдова Молдовы Россия России Украина Евросоюз Европейский Союз Гагаузия Гагаузии Комрат Кишинев Кишинёв Приднестровье Шор
Победа Евразия Возрождение Сила Альтернатива Партия Блок Суд Апелляционная Палата Конституционный Прокуратура Антикоррупционная
Министр Бывший Бывшая Депутат Башкан Лидер Президент Премьер Правительство Парламент""").split())
CONTEXT_WORDS = [norm(w) for w in ("sancț", "sanct", "dosar", "acuz", "condamn", "reținut", "retinut", "percheziț", "finanțare",
                                   "spălare", "corupere", "corupție", "dezinform", "destabiliz", "Șor", "Evrazia", "Victorie",
                                   "санкц", "обвин", "осужд", "задерж", "обыск", "финансир", "Шор", "Евразия", "Победа")]


ROLE_WORDS = tuple(norm(w) for w in (
    "procuror", "judecăt", "judecat", "magistrat", "avocat", "jurnalist", "reporter", "redactor", "președint", "presedint",
    "premier", "ministr", "secretar", "ambasador", "comisar", "purtăto", "purtato", "expert", "analist", "politolog",
    "director", "șeful", "sefa", "seful", "ofițer", "ofiter", "polițist", "politist", "anchetator", "executor",
    "прокурор", "судья", "судьи", "адвокат", "журналист", "президент", "премьер", "министр", "посол", "эксперт", "аналитик"))
_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁёȘșȚțĂăÂâÎîŞşŢţ-]+")
_CAP_LAT = re.compile(r"^(?:[A-ZȘȚĂÂÎ][a-zșțăâîşţ]{2,}(?:-[A-ZȘȚ][a-zșțăâî]+)?|[A-ZȘȚĂÂÎ]{3,})$")
_CAP_CYR = re.compile(r"^[А-ЯЁ][а-яё]{2,}$")


def extract_names(text):
    """Perechi „Prenume Nume” dintr-un titlu. Sunt sărite perechile precedate de o funcție
    (procurorul, judecătoarea, avocatul, jurnalistul, ministrul...), ca să nu fie propuși
    pentru monitorizare oamenii care doar instrumentează sau comentează un caz."""
    ms = list(_WORD_RE.finditer(text or ""))
    words = [m.group(0) for m in ms]
    out = []
    for i in range(len(words) - 1):
        a, b = words[i], words[i + 1]
        if not ((_CAP_LAT.match(a) and _CAP_LAT.match(b)) or (_CAP_CYR.match(a) and _CAP_CYR.match(b))):
            continue
        # numele și prenumele sunt separate doar de spațiu: „Spatari: «Datoria»”, „Hai, Alexandre” nu sunt nume
        if (text[ms[i].end():ms[i + 1].start()].strip() or ms[i].start() > 0 and text[ms[i].start() - 1] in "„«\"“'"):
            continue
        if a.isupper() and not b.isupper():
            continue
        na, nb = norm(a), norm(b)
        if na in NOT_NAMES or nb in NOT_NAMES or na.startswith(ROLE_WORDS):
            continue
        if i > 0 and norm(words[i - 1]).startswith(ROLE_WORDS):
            continue
        out.append(f"{a} {b.title() if b.isupper() else b}")
    return out


def observe_candidates(state, it, hits, matcher, pub):
    """Reține numele care apar în aceeași știre cu o persoană sancționată, într-un context relevant."""
    if not hits:
        return
    title = clean_title(it["title"])
    blob = norm(title + " " + it.get("summary", ""))
    if not any(c in blob for c in CONTEXT_WORDS):
        return
    cands = state.setdefault("candidates", {})
    for name in extract_names(title + ". " + it.get("summary", "")):
        if matcher.in_name(name) or matcher.in_text(name):
            continue  # persoană deja urmărită
        key = norm(name)
        c = cands.setdefault(key, {"name": name, "articles": [], "outlets": [], "linked": []})
        link = it.get("link") or title
        if link not in c["articles"]:
            c["articles"] = (c["articles"] + [link])[-20:]
            c.setdefault("dates", []).append((pub or dt.datetime.now(dt.timezone.utc)).isoformat())
            c.setdefault("titles", []).append(title)
        outlet = it.get("outlet") or source_outlet(it["title"])
        if outlet and outlet not in c["outlets"]:
            c["outlets"].append(outlet)
        for n in hits:
            if n not in c["linked"]:
                c["linked"].append(n)


def load_auto():
    auto = load_json(os.path.join(DATA, "persoane_auto.json"), {})
    for k in ("persoane", "propuse", "aprobate", "excluse"):
        auto.setdefault(k, [])
    return auto


def apply_approvals(auto):
    """Mută în monitorizare persoanele propuse al căror nume a fost scris la „aprobate”.
    Întoarce persoanele activate acum."""
    approved = {norm(x) for x in auto["aprobate"]}
    excluded = {norm(x) for x in auto["excluse"]}
    moved = []
    for p in list(auto["propuse"]):
        key = norm(p["name"])
        if key in excluded:
            auto["propuse"].remove(p)
        elif key in approved:
            auto["propuse"].remove(p)
            # A01, A02… doar pentru persoane; organizațiile monitorizate (O01, O02…) stau în aceeași listă, dar au alt prefix
            nr = [int(x["n"][1:]) for x in auto["persoane"] if re.fullmatch(r"A\d+", str(x.get("n", "")))]
            pid = "A" + str(max(nr, default=0) + 1).zfill(2)
            p.update({"n": pid, "id": f"{pid}-{re.sub(r'[^a-z0-9]+', '-', key).strip('-')}",
                      "auto": True, "since": local().strftime("%Y-%m-%d"), "aprobat": True})
            auto["persoane"].append(p)
            moved.append(p)
    auto["aprobate"] = [x for x in auto["aprobate"] if norm(x) not in {norm(p["name"]) for p in moved}]
    return moved


def promote_candidates(state, matcher, cfg):
    """Regula de propunere (config.json → auto_monitor): numele apare în cel puțin `min_articles` articole
    diferite, din cel puțin `min_outlets` publicații, în ultimele `window_days` zile, de fiecare dată alături
    de o persoană sancționată și de un cuvânt de context. Persoana NU intră singură în monitorizare:
    este doar PROPUSĂ (data/persoane_auto.json → „propuse”) și intră numai după ce numele ei e scris la
    „aprobate”. Maximum `max_per_month` propuneri pe lună. Întoarce lista propunerilor noi."""
    rule = {"min_articles": 3, "min_outlets": 2, "window_days": 30, "max_per_month": 5, **cfg.get("auto_monitor", {})}
    if not rule.get("enabled", True):
        return []
    path = os.path.join(DATA, "persoane_auto.json")
    auto = load_auto()
    excluded = {norm(x) for x in auto["excluse"]}
    known = {norm(p["name"]) for p in auto["persoane"] + auto["propuse"]}
    month = local().strftime("%Y-%m")
    proposed_this_month = sum(1 for p in auto["propuse"] + auto["persoane"] if p.get("propus", "").startswith(month))
    limit = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=rule["window_days"])).isoformat()
    new = []
    for key, c in list(state.get("candidates", {}).items()):
        recent = [d for d in c.get("dates", []) if d >= limit]
        if (key in excluded or key in known or matcher.in_text(c["name"])
                or not any(c["name"] in extract_names(t) for t in c.get("titles", []) or [c["name"]])):
            state["candidates"].pop(key, None)
            continue
        if len(recent) >= rule["min_articles"] and len(c["outlets"]) >= rule["min_outlets"]:
            if proposed_this_month >= rule["max_per_month"]:
                break
            p = {"name": c["name"], "variants": [c["name"]], "propus": local().strftime("%Y-%m-%d"),
                 "linked_to": [matcher.name_of(n) for n in c["linked"]], "motiv": c.get("titles", [])[-3:],
                 "articole": c.get("articles", [])[-3:], "context_required": []}
            auto["propuse"].append(p)
            new.append(p)
            proposed_this_month += 1
            del state["candidates"][key]
    # curățăm candidații vechi
    for key in [k for k, c in state.get("candidates", {}).items() if max(c.get("dates", [""])) < limit]:
        del state["candidates"][key]
    if new:
        save_json(path, auto)
    return new


def fmt_proposed(p, buttons=False):
    ex = "; ".join(f"„{esc(t)}”" for t in p["motiv"][:2])
    head = (f"🔍 <b>Propunere de monitorizare: {esc(p['name'])}</b>\n"
            f"Apare în mai multe articole alături de {esc(', '.join(p['linked_to']))}, de exemplu {ex}.\n")
    if buttons:
        return head + "Nu este adăugată automat. O urmărim?\n" + nota_butoane()
    return head + ("<i>Nu este adăugată automat. Pentru a o urmări, scrieți numele la „aprobate” în data/persoane_auto.json; "
                   "pentru a nu mai fi propusă, la „excluse”.</i>")


def fmt_activated(p):
    return (f"🆕 <b>Monitorizare extinsă: {esc(p['name'])}</b>\n"
            f"Adăugată după aprobare; apare în presă alături de {esc(', '.join(p.get('linked_to', [])))}. "
            "<i>Persoana nu este sancționată, este doar urmărită în presă.</i>")


# ───────────────────────── sumarul lunar și evaluarea RAV ─────────────────────────

RAV_SYSTEM = """Ești analist OSINT și redactezi în limba română un buletin lunar pentru un canal Telegram, citit pe telefon, despre persoanele sancționate în legătură cu Republica Moldova.
Lucrezi exclusiv cu materialele furnizate (știri numerotate, modificări în listele de sancțiuni, rezumatele fișelor). Nu adăuga fapte din afara lor.
Ai doar TITLURILE știrilor, nu textul lor: nu afirma mai mult decât spune titlul. Fiecare propoziție cu un fapt din perioadă (decizie, sentință, desemnare, anulare, declarație) are trimiterea {n} la știrea al cărei titlu o susține. Hotărârile instanțelor (cine, ce instanță, ce a decis, definitiv sau nu) le redai exact ca în titlu; dacă titlul e neclar, scrii „potrivit {n}” și nu tragi concluzii.
Reguli de formulare: descrii ce „a declarat”, „a anunțat”, „a decis” fiecare actor. Pentru fapte nedovedite printr-o hotărâre definitivă folosești „este acuzat” sau „potrivit sursei”. Nu califica persoanele; desemnarea într-o listă de sancțiuni nu este o condamnare.
Trimiterile la surse: scrii numărul știrii între acolade, {n}, exact în locul unde ar sta numele publicației; el va fi înlocuit automat cu numele publicației, ca hyperlink. Exemple: „relatează {12}”, „potrivit {3}”, „scrie {7}, iar {9} precizează că...”. Nu scrie separat numele publicației lângă {n} și nu face liste de surse.
Răspunsul este DOAR un obiect JSON, fără alt text:
{"sinteza": "1-2 propoziții despre tendința perioadei",
 "teme": [{"emoji": "un singur emoji potrivit temei", "titlu": "titlu scurt, max 7 cuvinte", "text": "2-3 propoziții narative cu trimiteri {n}"}],
 "rav": {"riscuri": "1-2 propoziții, cu nivelul (scăzut/mediu/ridicat)", "amenintari": "1-2 propoziții, cu nivelul", "vulnerabilitati": "1-2 propoziții, cu nivelul"},
 "de_urmarit": ["max 3 indicatori scurți pentru luna viitoare"]}
Folosește doar știrile care privesc perioada analizată și persoanele monitorizate; ignoră reluările unor evenimente mai vechi și știrile în care persoana e doar pomenită în treacăt. Grupează știrile pe teme (o temă = un subiect sau o persoană), maximum 5 teme, cele mai importante primele, câte 2 propoziții fiecare. Fiecare temă citează 1-3 surse, cele mai relevante. Câmpurile RAV au câte o propoziție. Textul total trebuie să încapă într-un singur mesaj Telegram: sub 2800 de caractere, fără numele publicațiilor (acelea se adaugă automat).
Dacă nu există știri noi în perioadă, „teme” este o listă goală, „sinteza” spune că monitorizarea nu a identificat evoluții noi, iar evaluarea RAV se face de fond, pe baza fișelor.
Dacă materialele sunt puține, spune în „sinteza” că evaluarea are încredere scăzută."""

RAV_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["sinteza", "teme", "rav", "de_urmarit"],
    "properties": {
        "sinteza": {"type": "string"},
        "teme": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                            "required": ["emoji", "titlu", "text"],
                                            "properties": {"emoji": {"type": "string"}, "titlu": {"type": "string"},
                                                           "text": {"type": "string"}}}},
        "rav": {"type": "object", "additionalProperties": False, "required": ["riscuri", "amenintari", "vulnerabilitati"],
                "properties": {"riscuri": {"type": "string"}, "amenintari": {"type": "string"},
                               "vulnerabilitati": {"type": "string"}}},
        "de_urmarit": {"type": "array", "items": {"type": "string"}}}}


MONTHS_RO = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie",
             "octombrie", "noiembrie", "decembrie"]


def report_period(arg):
    """Perioada sumarului: 'auto' = luna precedentă; '30z' = ultimele 30 de zile; 'AAAA-LL' = luna dată.
    Întoarce (început, sfârșit inclusiv, eticheta, numele fișierului)."""
    today = local().date()
    if arg in (None, "auto"):
        end = today.replace(day=1) - dt.timedelta(days=1)
        arg = end.strftime("%Y-%m")
    if arg.endswith("z") and arg[:-1].isdigit():
        start = today - dt.timedelta(days=int(arg[:-1]) - 1)
        return start, today, f"{start.strftime('%d.%m')}–{today.strftime('%d.%m.%Y')}", f"{today.isoformat()}_{arg}"
    y, m = map(int, arg.split("-"))
    start = dt.date(y, m, 1)
    end = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return start, end, f"{MONTHS_RO[m - 1]} {y}", arg


def backfill_period(start, end, matcher, cfg):
    """Completează dosarele de mențiuni cu știrile din perioadă care nu au fost înregistrate
    (de exemplu, publicate înainte ca dosarele să existe). Caută în Google News pe fiecare persoană."""
    srcs = [s for s in cfg.get("sources", []) if s.get("type") == "rss" and s.get("per_person") and s.get("enabled", True)]
    after, before = (start - dt.timedelta(days=1)).isoformat(), (end + dt.timedelta(days=1)).isoformat()
    events, kept, errors = [], [], 0
    for src in srcs:
        tmpl = re.sub(r"when:\d+[dhmy]", f"after:{after}+before:{before}", src["url"])
        if "after:" not in tmpl:
            continue
        for _, url in feed_urls({**src, "url": tmpl}, matcher.persons):
            try:
                items = parse_feed(fetch(url, timeout=30, retries=2))
            except Exception:  # noqa: BLE001
                errors += 1
                continue
            time.sleep(0.4)
            for it in items:
                try:
                    pub = email.utils.parsedate_to_datetime(it["date"]) if it["date"] else None
                    if pub and pub.tzinfo is None:
                        pub = pub.replace(tzinfo=dt.timezone.utc)
                except Exception:  # noqa: BLE001
                    pub = None
                if not pub or not (start <= local(pub).date() <= end):
                    continue
                hits = matcher.in_text(it["title"] + " " + it["summary"])
                if not hits:
                    continue
                toks = title_tokens(it["title"])
                if any(similar(toks, k) >= 0.55 for k in kept):
                    continue  # aceeași știre de la altă publicație
                kept.append(toks)
                events.append({"type": "news", "persons": hits, "src": src["label"],
                               "item": {**it, "pub": pub.isoformat()}})
    enrich_primary(events, cfg.get("primary_lookups_backfill", 60))  # linkul real al articolului + sursa primară
    record_mentions(events, matcher)
    print(f"Completare dosare {start}…{end}: {len(events)} știri găsite" + (f", {errors} căutări eșuate" if errors else ""))
    return len(events)


def period_mentions(start, end):
    """Mențiunile din dosare pentru perioadă, fără repetări (aceeași știre din mai multe publicații = una)."""
    folder = os.path.join(DATA, "mentiuni")
    items = []
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if f.endswith(".json"):
            items += [x for x in load_json(os.path.join(folder, f), [])
                      if start.isoformat() <= x.get("data", "") <= end.isoformat()]
    uniq = []
    for x in sorted(items, key=lambda x: (x["data"], x["titlu"])):
        toks = title_tokens(x["titlu"])
        ev = event_tokens(x["titlu"])
        def days(u):
            return abs((dt.date.fromisoformat(u["data"]) - dt.date.fromisoformat(x["data"])).days)
        same = next((u for u in uniq if (u["link"] == x["link"]) or similar(toks, u["_t"]) >= 0.55
                     or (days(u) <= 2 and same_event(ev, event_tokens(u["titlu"]), x["persoane"], u["persoane"],
                                                     days(u) * 24))), None)
        if same:
            for n in x["persoane"]:
                if n not in same["persoane"]:
                    same["persoane"].append(n)
            pub = x.get("publicatie")
            if pub and pub != same.get("publicatie") and pub not in same["alte_publicatii"]:
                same["alte_publicatii"].append(pub)
            continue
        uniq.append({**x, "persoane": list(x["persoane"]), "alte_publicatii": list(x.get("alte_publicatii", [])), "_t": toks})
    for u in uniq:
        u.pop("_t", None)
    return uniq


def image_page(urls):
    """Primul link de articol real (nu Google News, nu document oficial): Telegram afișează imaginea articolului."""
    for u in urls:
        d = domain(u or "")
        if u and u.startswith("http") and "google." not in d and not any(d.endswith(o) for o in OFFICIAL_DOMAINS):
            return u
    return None


# 09.12.2026 (cerut de utilizatoare): postarea are imaginea celei mai importante știri. Imaginea se ia din pagina
# articolului (og:image / twitter:image) sau din postarea Telegram, se descarcă de rularea însăși și se trimite ca
# fotografie (sendPhoto). Previzualizarea linkului de până acum depindea de Telegram, care adesea nu arăta nimic.
_OG_IMG = [re.compile(r'<meta[^>]+(?:property|name)\s*=\s*["\'](?:og:image(?::secure_url|:url)?|twitter:image(?::src)?)["\']'
                      r'[^>]*content\s*=\s*["\']([^"\']+)', re.I),
           re.compile(r'<meta[^>]+content\s*=\s*["\']([^"\']+)["\'][^>]*(?:property|name)\s*=\s*["\']'
                      r'(?:og:image(?::secure_url|:url)?|twitter:image(?::src)?)["\']', re.I),
           re.compile(r'<link[^>]+rel\s*=\s*["\']image_src["\'][^>]*href\s*=\s*["\']([^"\']+)', re.I)]
_TG_PHOTO = re.compile(r"tgme_widget_message_photo_wrap[^>]*background-image:\s*url\(['\"]?([^'\")]+)", re.I)
_NOT_PHOTO = ("logo", "favicon", "placeholder", "default-image", "default_image", "no-image", "noimage", "share-default",
              "og-default", "og_default", "avatar", "sprite", "blank.")
IMG_MIN_BYTES, IMG_MAX_BYTES = 12_000, 9_500_000


def page_image(page, base_url):
    """Adresa imaginii principale din HTML-ul unei pagini (og:image, twitter:image, image_src, foto din postarea
    Telegram) sau "" dacă nu există ori e evident o siglă/imagine implicită."""
    if not page:
        return ""
    for rx in [_TG_PHOTO] + _OG_IMG:
        for mm in rx.finditer(page):
            u = html.unescape(mm.group(1).strip())
            if u.startswith("//"):
                u = "https:" + u
            u = urllib.parse.urljoin(base_url, u)
            low = u.lower()
            if u.startswith(("http", "file:")) and not any(x in low for x in _NOT_PHOTO) and not low.endswith((".svg", ".ico")):
                return u
    return ""


def image_kind(data):
    """jpg/png/webp/gif după primii octeți; None pentru orice altceva (pagină de eroare, SVG etc.)."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def _tg_post_url(u):
    """https://t.me/s/canal/123 sau https://t.me/canal/123 → pagina „embed” a postării (are fotografia, nu sigla canalului)."""
    m_ = re.match(r"https?://(?:t|telegram)\.me/(?:s/)?([A-Za-z0-9_]+)/(\d+)", u or "")
    return f"https://t.me/{m_.group(1)}/{m_.group(2)}?embed=1" if m_ else ""


def main_image(groups, max_pages=6):
    """Imaginea pentru postare: a celei mai importante știri (prima din primul grup); dacă pagina ei nu are imagine
    bună, a următoarei știri ca importanță. Presa de stat rusă și documentele oficiale nu dau imaginea.
    Întoarce {"data", "kind", "img", "page", "event"} sau None."""
    if os.environ.get("MONITOR_NO_LINKCHECK"):  # teste / rulări fără rețea
        return None
    tried = 0
    for g in groups:
        for e in g["events"]:
            it = e.get("item") or {}
            url = it.get("article") or it.get("link") or ""
            outlet = (it.get("outlet") or "").replace("Telegram · ", "")
            d = domain(url)
            if (not url.startswith(("http", "file:")) or "google." in d or state_media(outlet, url)
                    or any(d.endswith(o) for o in OFFICIAL_DOMAINS)):
                continue
            if tried >= max_pages:
                return None
            tried += 1
            page_url = _tg_post_url(url) or url
            try:
                page = (fetch(page_url, timeout=15, retries=1)[:3_000_000].decode("utf-8", "replace")
                        if page_url.startswith("file:") else article_page(page_url, timeout=15))
            except Exception:  # noqa: BLE001
                page = ""
            img = page_image(page, page_url)
            if not img:
                continue
            try:
                data = fetch(img, timeout=20, retries=1)
            except Exception:  # noqa: BLE001
                continue
            kind = image_kind(data)
            if kind and IMG_MIN_BYTES <= len(data) <= IMG_MAX_BYTES:
                return {"data": data, "kind": kind, "img": img, "page": url, "event": e}
    return None


def photo_caption(pic, matcher=None):
    """Legenda fotografiei trimise separat (când textul nu încape în legenda de 1024 de caractere):
    titlul știrii pe care o ilustrează + publicația, cu link."""
    e = pic["event"]
    title = onest_title(e["item"], 300)
    return f"📸 <b>{esc(title)}</b>\n{news_link(e, matcher)}"


def link_refs(text, uniq):
    """Înlocuiește {n} (sau {n, m}) cu numele publicației, ca hyperlink. Textul e deja curățat de HTML."""
    def one(i):
        if 1 <= i <= len(uniq):
            x = uniq[i - 1]
            name = x.get("publicatie") or domain(x["link"]) or "sursa"
            return f'<a href="{esc(x["link"])}">{esc(name)}</a>'
        return ""

    def rep(m):
        refs = [one(int(n)) for n in re.findall(r"\d+", m.group(0))]
        refs = [r for r in refs if r]
        return " și ".join(refs) if refs else ""
    out = re.sub(r"[{\[]\s*\d+(?:\s*[,;]\s*\d+)*\s*[}\]]", rep, text)
    return re.sub(r"\s+([,.;:])", r"\1", out).strip()


def visible_len(html_text):
    """Lungimea pe care o numără Telegram: doar textul vizibil, fără etichete HTML și adrese de link."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", html_text)))


def first_sentences(text, n):
    parts = re.split(r"(?<=[.!?])\s+(?=[A-ZȘȚĂÂÎА-Я„])", text.strip())
    return " ".join(parts[:n])


def render_report(label, uniq, per, sanctions, new_auto, rav, max_themes=6, max_sent=3, max_watch=3):
    """Construiește mesajul Telegram (HTML) în stilul canalului: blocuri scurte cu emoji și titlu, hyperlinkuri în text."""
    top = sorted(per.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:3]
    lines = [f"🗓 <b>Sumar lunar: {esc(label)}</b>"]
    if uniq:
        stat = f"{len(uniq)} {'subiect' if len(uniq) == 1 else 'subiecte'} (știri unice), {len(per)} {'persoană' if len(per) == 1 else 'persoane'} în atenția presei"
        if top:
            stat += "; cele mai menționate: " + ", ".join(f"{esc(n)} ({len(v)})" for n, v in top)
        lines.append(f"<i>{stat}.</i>")
    if isinstance(rav, dict) and rav.get("sinteza"):
        lines.append(link_refs(esc(rav["sinteza"]), uniq))
    elif not uniq:
        lines.append("Monitorizarea nu a identificat știri sau modificări noi în această perioadă.")

    if sanctions:
        txt = "; ".join(f'<a href="{esc(x["link"])}">{esc(x["titlu"])}</a> ({esc(x["data"][8:10])}.{esc(x["data"][5:7])})'
                        for x in sanctions[:5])
        lines += ["", "🏛 <b>Modificări în listele de sancțiuni</b>", txt + "."]
    if isinstance(rav, dict):
        for t in rav.get("teme", [])[:max_themes]:
            lines += ["", f"{esc(t.get('emoji', '📌'))} <b>{esc(t.get('titlu', ''))}</b>",
                      link_refs(esc(first_sentences(t.get("text", ""), max_sent)), uniq)]
    elif uniq:  # fără analiza Claude: cele mai recente știri, câte un rând, cu linkul pe publicație
        lines += ["", "📰 <b>Știri principale</b>"]
        for x in sorted([x for x in uniq if x["tip"] != "sanctiune"], key=lambda x: x["data"], reverse=True)[:8]:
            lines.append(f'• {esc(clean_title(x["titlu"]))}, relatează <a href="{esc(x["link"])}">'
                         f'{esc(x.get("publicatie") or domain(x["link"]))}</a>.')
    if new_auto:
        lines += ["", "🆕 <b>Persoane noi în monitorizare</b>",
                  "; ".join(f"{esc(p['name'])} (apare alături de {esc(', '.join(p['linked_to']))})" for p in new_auto) + "."]
    if isinstance(rav, dict) and rav.get("rav"):
        r = rav["rav"]
        rs = max(max_sent - 1, 1)
        lines += ["", "📊 <b>Evaluare RAV</b>" + ("" if uniq else " <i>(de fond, pe baza fișelor)</i>"),
                  f"<b>Riscuri:</b> {link_refs(esc(first_sentences(r.get('riscuri', ''), rs)), uniq)}",
                  f"<b>Amenințări:</b> {link_refs(esc(first_sentences(r.get('amenintari', ''), rs)), uniq)}",
                  f"<b>Vulnerabilități:</b> {link_refs(esc(first_sentences(r.get('vulnerabilitati', ''), rs)), uniq)}"]
        if rav.get("de_urmarit") and max_watch:
            lines += ["", "🔭 <b>De urmărit</b>"] + [f"• {link_refs(esc(x), uniq)}" for x in rav["de_urmarit"][:max_watch]]
    elif isinstance(rav, str) and rav:
        lines += ["", f"<i>{esc(rav)}</i>"]
    return "\n".join(lines)


def monthly_report(period_arg, matcher, state, cfg, tg, backfill=True, admin=None):
    """Sumarul perioadei, în stilul canalului: blocuri scurte, hyperlinkuri pe numele publicațiilor, evaluare RAV.
    Un singur mesaj; se împarte (între blocuri) doar dacă depășește limita Telegram.
    Dacă există un chat de administrare (admin_chat_id), sumarul e trimis acolo ca CIORNĂ și salvat;
    ajunge în canal abia după comanda --publish (în GitHub: acțiunea „publica-sumar”)."""
    start, end, label, fname = report_period(period_arg)
    if backfill:
        try:
            backfill_period(start, end, matcher, cfg)
        except Exception as e:  # noqa: BLE001
            print("Completarea dosarelor a eșuat:", e)
    try:
        fixed, tried = repair_links(cfg.get("link_repairs_monthly", 150))
        print(f"Linkuri Google reparate înainte de sumar: {fixed} din {tried}")
    except Exception as e:  # noqa: BLE001
        print("Repararea linkurilor a eșuat:", e)
    uniq = period_mentions(start, end)
    per = {}
    for x in uniq:
        for name in x["persoane"]:
            per.setdefault(name, []).append(x)
    auto = load_auto()["persoane"]
    new_auto = [p for p in auto if start.isoformat() <= p.get("since", "")[:10] <= end.isoformat()]
    sanctions = [x for x in uniq if x["tip"] == "sanctiune"]

    if os.environ.get("ANTHROPIC_API_KEY"):
        rav = rav_analysis(uniq, per, label, cfg)
    elif uniq:
        rav = "Evaluarea RAV nu a rulat: lipsește secretul ANTHROPIC_API_KEY în GitHub."
    else:
        rav = None
    footer = "\n\n<i>" + esc(cfg.get("footer", "")) + "</i>" if cfg.get("footer") else ""
    # un singur mesaj: dacă textul depășește limita Telegram, se scurtează treptat (mai puține teme, fraze mai puține)
    for themes, sent, watch in ((6, 3, 3), (5, 2, 3), (5, 2, 2), (4, 2, 2), (4, 1, 2), (3, 1, 0), (2, 1, 0)):
        text = render_report(label, uniq, per, sanctions, new_auto, rav, themes, sent, watch)
        if visible_len(text + footer) <= TG_VISIBLE_LIMIT:
            break

    os.makedirs(os.path.join(DATA, "rapoarte"), exist_ok=True)
    plain = re.sub(r'<a href="([^"]+)">([^<]+)</a>', r"[\2](\1)", text)
    plain = html.unescape(re.sub(r"</?[bi]>", "", plain))
    with open(os.path.join(DATA, "rapoarte", f"{fname}.md"), "w", encoding="utf-8") as f:
        f.write(plain + "\n\n## Toate știrile din perioadă\n\n"
                + "\n".join(f"- {x['data']} [{x['titlu']}]({x['link']}) · {x.get('publicatie', '')}" for x in uniq) + "\n")

    # imaginea de deasupra: din știrea principală (prima trimitere din prima temă), altfel din cea mai recentă știre
    order = []
    if isinstance(rav, dict):
        for t in rav.get("teme", []):
            order += [int(n) for n in re.findall(r"[{\[]\s*(\d+)", t.get("text", ""))]
    links = [uniq[i - 1]["link"] for i in order if 1 <= i <= len(uniq)]
    links += [x["link"] for x in sorted(uniq, key=lambda x: x["data"], reverse=True) if x["tip"] != "sanctiune"]
    img = image_page(links)
    parts = [text] if visible_len(text + footer) <= TG_VISIBLE_LIMIT else split_blocks(text, TG_LIMIT - len(footer) - 20)
    if admin is not None:
        dpath = os.path.join(DATA, "rapoarte", f"{fname}.ciorna.json")
        before = load_json(dpath, {}).get("publicat") or load_json(dpath, {}).get("publicat_anterior")
        save_json(dpath, {"perioada": label, "parts": parts, "footer": footer, "img": img, "publicat": False,
                          "publicat_anterior": before or False, "creat": local().isoformat(timespec="minutes")})
        note = ("Citiți textul de mai jos. Dacă e corect, publicați-l în canal din GitHub: Actions → "
                "monitor-sanctiuni → Run workflow → „publica-sumar”. Dacă nu, nu faceți nimic.")
        if before:
            note = (f"⚠ Sumarul pentru această perioadă a fost deja publicat în canal ({esc(before)}). "
                    "Ciorna nouă NU va fi publicată, ca să nu apară de două ori. Dacă totuși vreți o versiune corectată, "
                    "rulați „publica-sumar-din-nou”.")
        ok = admin.send(f"📝 <b>CIORNĂ, nepublicată: sumarul pentru {esc(label)}</b>\n" + note)
        for i, part in enumerate(parts):
            ok &= admin.send(part.rstrip() + (footer if i == len(parts) - 1 else ""), image_url=img if i == 0 else None)
        check = draft_check(rav, uniq)
        if check:
            for piece in split_blocks(check, TG_LIMIT - 50):
                admin.send(piece)
        return ok
    return send_parts(tg, parts, footer, img)


def send_parts(tg, parts, footer, img):
    ok = True
    for i, part in enumerate(parts):
        ok &= tg.send(part.rstrip() + (footer if i == len(parts) - 1 else ""), image_url=img if i == 0 else None)
    return ok


def publish_draft(tg, force=False):
    """Trimite în canal cea mai recentă ciornă de sumar nepublicată, exact cum a fost aprobată.
    O perioadă deja publicată nu se republică decât cu force=True."""
    folder = os.path.join(DATA, "rapoarte")
    drafts = sorted((os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".ciorna.json")),
                    key=os.path.getmtime) if os.path.isdir(folder) else []
    for path in reversed(drafts):
        d = load_json(path, {})
        if d.get("publicat"):
            continue
        if d.get("publicat_anterior") and not force:
            print(f"Ciorna {d.get('perioada')}: perioada a fost deja publicată ({d['publicat_anterior']}); nu o retrimit.")
            return True
        links = repaired_links()
        ok = send_parts(tg, [swap_links(x, links) for x in d["parts"]], d.get("footer", ""), d.get("img"))
        if ok:
            d["publicat"] = local().isoformat(timespec="minutes")
            save_json(path, d)
        print(f"Ciorna {d.get('perioada')}: {'publicată' if ok else 'eroare la trimitere'}")
        return ok
    print("Nu există nicio ciornă nepublicată.")
    return True


def split_blocks(text, size):
    """Împarte la liniile goale dintre blocuri, ca să nu se rupă un bloc în două mesaje."""
    parts, cur = [], ""
    for block in text.split("\n\n"):
        if len(cur) + len(block) + 2 > size and cur:
            parts.append(cur)
            cur = ""
        if len(block) > size:
            parts += split_text(block, size)
            continue
        cur += ("\n\n" if cur else "") + block
    if cur.strip():
        parts.append(cur)
    return parts


def split_text(text, size):
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > size:  # paragraf foarte lung: se taie la spațiu
            cut = line.rfind(" ", 0, size) if " " in line[:size] else size
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(line[:cut] + "\n")
            line = line[cut:].lstrip()
        if len(cur) + len(line) + 1 > size and cur:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur)
    return parts


def rav_analysis(uniq, per, label, cfg):
    """Cere lui Claude sinteza pe teme și evaluarea RAV, ca JSON. Întoarce dict, sau un text scurt la eroare."""
    import anthropic  # instalat în workflow doar pentru pasul lunar

    fise = {}
    folder = os.path.join(DATA, "persons")
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        d = load_json(os.path.join(folder, f), {})
        if d.get("name") and (not per or d["name"] in per):
            fise[d["name"]] = f"[{d.get('category', '')}] {d.get('summary', '')}"
    material = [f"Perioada analizată: {label}.", "", "REZUMATELE FIȘELOR (registrul OSINT 2026):"]
    material += [f"- {k}: {v}" for k, v in fise.items()]
    material += ["", "ȘTIRI ȘI MODIFICĂRI ÎN PERIOADĂ (numărul {n} se folosește pentru trimiteri):"]
    if uniq:
        material += [f"{{{i}}} {x['data']} · {x['tip']} · {', '.join(x['persoane'])} · {x['titlu']} · {x.get('publicatie', '')}"
                     + (f" (preluată și de {', '.join(x['alte_publicatii'])})" if x.get("alte_publicatii") else "")
                     + (" · are sursă primară oficială" if x.get("sursa_primara") else "")
                     for i, x in enumerate(uniq, 1)]
    else:
        material.append("Niciuna. Fă evaluarea de fond pe baza fișelor, conform instrucțiunilor.")
    client = anthropic.Anthropic()
    base = dict(model=cfg.get("rav_model", "claude-opus-5-5"), max_tokens=16000, system=RAV_SYSTEM,
                messages=[{"role": "user", "content": "\n".join(material)}])

    def call(output_config):
        req = dict(base, output_config=output_config)
        try:  # cu rezervă automată pe alt model dacă cererea e refuzată
            return client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **req)
        except (TypeError, anthropic.BadRequestError):
            return client.messages.create(**req)

    try:
        try:
            resp = call({"effort": "high", "format": {"type": "json_schema", "schema": RAV_SCHEMA}})
        except anthropic.BadRequestError:
            resp = call({"effort": "high"})
    except anthropic.APIStatusError as e:
        return f"Evaluarea RAV nu a putut fi generată (eroare API {e.status_code})."
    except anthropic.APIConnectionError:
        return "Evaluarea RAV nu a putut fi generată (eroare de conexiune)."
    if resp.stop_reason == "refusal":
        return "Evaluarea RAV nu a putut fi generată pentru această perioadă."
    raw = "\n".join(b.text for b in resp.content if b.type == "text").strip()
    try:
        return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
    except ValueError:
        return {"sinteza": raw[:1500], "teme": [], "rav": {}, "de_urmarit": []}


def draft_check(rav, uniq):
    """Fișa de verificare pentru ciornă (doar în chatul de administrare): pentru fiecare temă, titlurile
    știrilor citate, ca afirmațiile să poată fi comparate cu sursele; plus frazele fără nicio sursă."""
    if not isinstance(rav, dict):
        return ""
    lines, loose = [], []
    blocks = [("Sinteza", rav.get("sinteza", ""))] + [(t.get("titlu", ""), t.get("text", "")) for t in rav.get("teme", [])]
    for title, text in blocks:
        refs = [int(n) for n in re.findall(r"[{\[]\s*(\d+)", text or "")]
        cited = [uniq[i - 1] for i in dict.fromkeys(refs) if 1 <= i <= len(uniq)]
        if cited:
            lines.append(f"<b>{esc(title)}</b>: " + "; ".join(f'„<a href="{esc(x["link"])}">{esc(clean_title(x["titlu"]))}</a>”'
                                                              for x in cited[:3]))
        for sent in re.split(r"(?<=[.!?])\s+", text or ""):
            if sent.strip() and not re.search(r"[{\[]\s*\d+", sent) and title != "Sinteza":
                loose.append(f"• {esc(sent.strip())}")
    out = []
    if lines:
        out.append("🔎 <b>Verificare înainte de publicare</b>\nComparați fiecare temă cu titlurile știrilor citate:\n"
                   + "\n".join(lines))
    if loose:
        out.append("⚠ <b>Fraze fără sursă, de verificat sau de scos:</b>\n" + "\n".join(loose[:8]))
    return "\n\n".join(out)


def refresh_report_links():
    """Rescrie sumarele salvate (data/rapoarte/*.md) cu linkurile Google deja reparate."""
    folder = os.path.join(DATA, "rapoarte")
    links = repaired_links()
    n = 0
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) and links else []:
        if f.endswith(".md"):
            path = os.path.join(folder, f)
            with open(path, encoding="utf-8") as fh:
                old = fh.read()
            new = swap_links(old, links)
            if new != old:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(new)
                n += 1
    return n


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


# ───────────────────────── Telegram ─────────────────────────

def esc(s):
    return html.escape(str(s or ""), quote=True)


class Telegram:
    def __init__(self, token, chat_id, dry_run, outbox):
        self.token, self.chat_id = token, chat_id
        self.dry = dry_run or not (token and chat_id)
        self.outbox = outbox
        self.sent_ids = []  # 09.12.2026: numerele mesajelor trimise (pentru sterge_postare.py)
        self.sent_texts = []  # 11.12.2026: textul mesajelor trimise (arhiva verificată de analiza/verificare_reguli.py)

    def api(self, method, params):
        """Apel simplu la Bot API; întoarce câmpul „result” sau None (eroarea e afișată în jurnal)."""
        data = urllib.parse.urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else v)
                                       for k, v in params.items()}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    f"https://api.telegram.org/bot{self.token}/{method}", data=data), timeout=30) as r:
                return json.load(r).get("result")
        except urllib.error.HTTPError as e:
            self.last_error = f"{e.code}: {e.read().decode(errors='replace')[:200]}"
        except Exception as e:  # noqa: BLE001
            self.last_error = str(e)[:200]
        print(f"Telegram {method}: {self.last_error}", file=sys.stderr)
        return None

    def ask(self, text, rows):
        """Mesaj cu butoane sub el (rows = rânduri de (eticheta, valoare)); întoarce numărul mesajului sau None."""
        if self.dry:
            self.send(text + "\n" + "\n".join(" ".join(f"[{t}]" for t, _ in r) for r in rows))
            return 0
        res = self.api("sendMessage", {"chat_id": self.chat_id, "text": text, "parse_mode": "HTML",
                                       "link_preview_options": {"is_disabled": True},
                                       "reply_markup": {"inline_keyboard": [[{"text": t, "callback_data": v} for t, v in r]
                                                                            for r in rows]}})
        time.sleep(1.1)
        return res.get("message_id") if res else None

    def edit(self, msg_id, text):
        """Înlocuiește textul unui mesaj trimis de bot și îi scoate butoanele."""
        if self.dry or not msg_id:
            return bool(self.dry)
        return self.api("editMessageText", {"chat_id": self.chat_id, "message_id": msg_id, "text": text,
                                            "parse_mode": "HTML", "link_preview_options": {"is_disabled": True},
                                            "reply_markup": {"inline_keyboard": []}}) is not None

    def send(self, text, image_url=None):
        """image_url: pagina (articolul) a cărei imagine apare mare, deasupra textului, prin previzualizarea linkului."""
        if self.dry:
            if image_url:
                text = f"[imagine deasupra textului, din: {image_url}]\n" + text
            os.makedirs(self.outbox, exist_ok=True)
            fn = os.path.join(self.outbox, dt.datetime.now().strftime("%Y%m%d") + ".txt")
            with open(fn, "a", encoding="utf-8") as f:
                f.write(text + "\n\n────────\n\n")
            print("[dry-run]\n" + text + "\n")
            self.sent_texts.append(text)
            return True
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        preview = ({"url": image_url, "prefer_large_media": True, "show_above_text": True} if image_url
                   else {"is_disabled": True})
        payload = urllib.parse.urlencode({"chat_id": self.chat_id, "text": text, "parse_mode": "HTML",
                                          "link_preview_options": json.dumps(preview)}).encode()
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, data=payload)
                with urllib.request.urlopen(req, timeout=30) as r:
                    res = json.load(r)
                    if res.get("ok"):
                        self.sent_ids.append((res.get("result") or {}).get("message_id"))
                        self.sent_texts.append(text)
                        time.sleep(1.1)  # limita Telegram: ~20 mesaje/minut într-un canal
                        return True
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                if e.code == 429:
                    wait = json.loads(body).get("parameters", {}).get("retry_after", 5)
                    time.sleep(wait + 1)
                    continue
                if image_url and e.code == 400:  # previzualizarea nu a mers: trimitem fără imagine
                    return self.send(text)
                print(f"Telegram {e.code}: {body}", file=sys.stderr)
                return False
            except Exception as e:  # noqa: BLE001
                print(f"Telegram: {e}", file=sys.stderr)
                time.sleep(2 ** attempt)
        return False


    def send_photo(self, data, caption, kind="jpg", note=""):
        """Fotografie încărcată direct (nu prin link), cu legendă HTML (cel mult 1024 de caractere vizibile)."""
        if self.dry:
            return self.send(f"[fotografie {kind}, {len(data) // 1024} KB{', din: ' + note if note else ''}]\n" + caption)
        boundary = "----monitor" + hashlib.sha256(data[:4096]).hexdigest()[:24]
        parts = []
        for k, v in (("chat_id", str(self.chat_id)), ("caption", caption), ("parse_mode", "HTML")):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        mime = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}.get(kind, "image/jpeg")
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="stire.{kind}"\r\n'
                     f"Content-Type: {mime}\r\n\r\n".encode() + data + b"\r\n")
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        for attempt in range(3):
            try:
                req = urllib.request.Request(f"https://api.telegram.org/bot{self.token}/sendPhoto", data=body,
                                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    res = json.load(r)
                    if res.get("ok"):
                        self.sent_ids.append((res.get("result") or {}).get("message_id"))
                        self.sent_texts.append(caption)
                        time.sleep(1.1)
                        return True
            except urllib.error.HTTPError as e:
                err = e.read().decode(errors="replace")
                if e.code == 429:
                    time.sleep(json.loads(err).get("parameters", {}).get("retry_after", 5) + 1)
                    continue
                print(f"Telegram sendPhoto {e.code}: {err[:200]}", file=sys.stderr)
                return False
            except Exception as e:  # noqa: BLE001
                print(f"Telegram sendPhoto: {e}", file=sys.stderr)
                time.sleep(2 ** attempt)
        return False

    def send_with_photo(self, text, pic, matcher=None, fallback_url=None):
        """Mesajul rulării cu imaginea celei mai importante știri.
        Textul încape în legendă (≤1024 caractere vizibile) → un singur mesaj: fotografia cu textul dedesubt.
        Altfel → fotografia (cu titlul știrii și publicația) și imediat sub ea mesajul cu textul întreg.
        Dacă fotografia nu poate fi trimisă, mesajul pleacă oricum (cu previzualizarea de până acum)."""
        if not pic:
            return self.send(text, image_url=fallback_url)
        if visible_len(text) <= TG_CAPTION_LIMIT and len(text) < 4000:
            if self.send_photo(pic["data"], text, pic["kind"], pic["img"]):
                return True
            return self.send(text, image_url=fallback_url)
        cap = photo_caption(pic, matcher)
        if visible_len(cap) > TG_CAPTION_LIMIT:
            cap = f"📸 {news_link(pic['event'], matcher)}"
        if self.send_photo(pic["data"], cap, pic["kind"], pic["img"]):
            return self.send(text)
        return self.send(text, image_url=fallback_url)


def digest_message(events, header, footer, matcher, limit=None, tail=""):
    """Toate noutățile unei rulări într-un SINGUR mesaj Telegram (limita: 4096 caractere vizibile).
    08.12.2026 (cerut de utilizatoare): știrile sunt grupate pe persoană — un bloc pe persoană (iconiță + nume bold,
    cu organizațiile ei) și UN paragraf narativ care le îmbină, cu hyperlinkurile în text (fără „Sursa:”).
    Postările Telegram intră în paragraful persoanei, marcate „(neverificat)”. `tail` = evaluarea RAV, la final.
    Dacă nu încape: fără RAV, apoi paragraful fără Claude, apoi doar titlurile-hyperlink, apoi ultimele persoane
    sunt înlocuite cu „… și încă N” (știrile rămân în dosarele persoanelor, pe site)."""
    limit = limit or TG_VISIBLE_LIMIT
    other = [e for e in events if e["type"] != "news"]
    groups = news_groups([e for e in events if e["type"] == "news"])

    def render(n_groups, mode, tmax=None, rav=True):
        blocks = [e["text"] for e in other]
        kept = groups[:n_groups]
        blocks += [fmt_group(g, matcher, mode, tmax) for g in kept]
        left = sum(len(g["events"]) for g in groups[n_groups:])
        if left:
            blocks.append(f"➕ <i>… și încă {left} {'noutate' if left == 1 else 'noutăți'}, "
                          "păstrate în dosarele persoanelor de pe site.</i>")
        if tail and rav:
            blocks.append(tail)
        return header + "".join("\n\n" + b for b in blocks) + footer

    n = len(groups)
    for mode, tmax, rav in (("par", None, True), ("par", None, False), ("desc", None, False),
                            ("compact", 110, False), ("compact", 80, False), ("compact", 60, False)):
        msg = render(n, mode, tmax, rav)
        if visible_len(msg) <= limit:
            return msg
    for k in range(n - 1, 0, -1):
        msg = render(k, "compact", 60, False)
        if visible_len(msg) <= limit:
            return msg
    return render(min(1, n), "compact", 60, False)


def discovered_message(events, matcher):
    """Mesaj pentru canalul de ciorne: postările relevante din canalele descoperite automat (neaprobate)."""
    chans = sorted({(e["item"].get("tg") or "") for e in events if e["item"].get("tg")})
    head = (f"📡 <b>Canale Telegram descoperite (neaprobate): {len(events)} "
            f"{'postare' if len(events) == 1 else 'postări'}</b>\nNu au apărut în canalul public. Fiecare canal nou primește "
            "mai jos un mesaj separat cu butoane: aprobare cu nivelul A1–A5 sau respingere.")
    foot = "\n\nCanale: " + ", ".join(f'<a href="https://t.me/{esc(c)}">@{esc(c)}</a>' for c in chans[:15])
    return digest_message(events, head, foot, matcher)


def quiet_run_message(events, report, stamp):
    """06.12.2026: când rularea nu are nimic pentru canalul principal, canalul tace; ca să nu pară că monitorizarea
    s-a oprit, canalul de ciorne primește o notă scurtă: de ce nu s-a publicat nimic."""
    news = [e for e in events if e["type"] == "news"]
    dup = sum(int(x) for r in report for x in re.findall(r"(\d+) repetate omise", r))
    seen = sum(int(x) for r in report for x in re.findall(r"(\d+) (?:articole|postări) noi văzute", r))
    stale = [e for e in news if e.get("quiet") == "vechi"]
    lines = [f"ℹ️ <b>Monitorizarea de {esc(stamp)}: nimic nou pentru canalul principal</b>",
             "Rularea a mers normal; nu a fost nicio știre nouă care să treacă filtrele, deci canalul nu a primit mesaj.",
             f"• articole și postări noi citite: {seen}",
             f"• aceeași știre deja publicată (repetări omise): {dup}"]
    if stale:
        lines.append(f"• știri vechi readuse de fluxuri (doar în dosare): {len(stale)}")
        lines += [f"   – {esc(clean_title(e['item'].get('title', ''))[:90])} ({esc(e.get('stale', ''))})" for e in stale[:5]]
    n = sum(1 for e in news if e.get("quiet") == "sursa")
    if n:
        lines.append(f"• sursa nu răspunde, fără altă publicație (doar în dosare): {n}")
    n = sum(1 for e in news if e.get("quiet") == "descoperit")
    if n:
        lines.append(f"• din canale Telegram încă neaprobate: {n}")
    n = sum(1 for e in news if e.get("quiet") is True)
    if n:
        lines.append(f"• fără legătură cu sancțiunile sau doar pentru dosare: {n}")
    off = [e for e in news if e.get("quiet") in ("fara_mentiune", "fara_legatura")]
    if off:  # 09.12.2026: găsite prin căutarea numelui, dar articolul nu numește persoana: nici canal, nici dosar
        lines.append(f"• oprite, persoana nu e numită în articol / fără legătură cu ea: {len(off)}")
        lines += [f"   – {esc(clean_title(e['item'].get('title', ''))[:90])}" for e in off[:5]]
    return "\n".join(lines)


def chunk(messages, header, footer):
    """Grupează mesajele în blocuri sub limita Telegram."""
    out, cur = [], header
    for m in messages:
        piece = "\n\n" + m
        if len(cur) + len(piece) + len(footer) > TG_LIMIT and cur != header:
            out.append(cur + footer)
            cur = header + " (cont.)"
        cur += piece[:TG_LIMIT - len(header) - len(footer) - 20]
    if cur.strip() != header.strip():
        out.append(cur + footer)
    return out


# ───────────────────────── aprobări prin butoane (canalul de ciorne) ─────────────────────────
# 05.12.2026, cerut de utilizatoare: fiecare propunere (sursă Telegram nouă sau persoană nouă) vine în canalul de
# ciorne ca mesaj separat, cu butoane. Nu există server pornit tot timpul, așa că apăsările sunt citite de rularea
# următoare (getUpdates, păstrate de Telegram 24 de ore; butoanele rămân pe mesaj până la aplicare, deci o apăsare
# poate fi refăcută oricând). Rularea aplică alegerea (config.json, niveluri_surse.json, data/persoane_auto.json)
# și schimbă mesajul: butoanele dispar și apare decizia. Dacă au fost mai multe apăsări pe același mesaj, contează ultima.
NIVEL_SCURT = {"A1": "oficial", "A2": "presă independentă", "A3": "site de știri", "A4": "propagandă",
               "A5": "Telegram neconfirmat"}
NOTA_BUTOANE = ("<i>Alegerea se aplică la următoarea rulare (7:15, 12:15, 17:15, 22:15); atunci butoanele dispar "
                "și aici apare decizia. Până atunci o puteți schimba apăsând alt buton.</i>")
# 05.12.2026: cu programul Cloudflare (cloudflare/aprobari-worker.js, webhook setat) butoanele răspund imediat, iar
# alegerea e aplicată în ~1 minut de workflow-ul „aprobare” (monitor.py --aplica). INSTANT se află la fiecare rulare.
NOTA_INSTANT = "<i>După apăsare, butoanele dispar imediat; alegerea se aplică în aproximativ un minut.</i>"
INSTANT = [False]


def nota_butoane():
    return NOTA_INSTANT if INSTANT[0] else NOTA_BUTOANE


WORKER_URL = "https://aprobari-butoane.daria-russu1.workers.dev"


def detect_instant(admin, state=None):
    """Webhook setat = programul Cloudflare primește apăsările (getUpdates nu mai merge).

    09.12.2026: webhook-ul botului fusese mutat pe alt program (n8n „Santinela”), iar butoanele din ciorne
    nu mai făceau nimic. Dacă webhook-ul arată spre altă adresă decât programul Cloudflare, se trimite în
    ciorne un avertisment cu linkul de repornire (cel mult o dată la 24 de ore)."""
    if admin is not None and not admin.dry:
        info = admin.api("getWebhookInfo", {}) or {}
        url = info.get("url") or ""
        INSTANT[0] = bool(url)
        if url and "aprobari-butoane" not in url and state is not None:
            now = time.time()
            if now - state.get("webhook_alerta", 0) > 23 * 3600:
                gazda = urllib.parse.urlparse(url).netloc or url[:60]
                ok = admin.send("⚠️ <b>Butoanele din ciorne nu funcționează</b>\n"
                                f"Botul trimite apăsările la alt program (<code>{esc(gazda)}</code>), nu la "
                                "programul de aprobări. Pentru reparare deschideți o dată în browser:\n"
                                f"{WORKER_URL}/porneste\n"
                                "<i>Atenție: un bot are un singur webhook. Dacă alt program (de ex. n8n) folosește "
                                "același bot, dați-i acelui program un bot propriu, altfel îl va muta din nou.</i>")
                if ok:
                    state["webhook_alerta"] = now
    return INSTANT[0]


def merge_decisions(state, folder, remove=True):
    """Deciziile aplicate de workflow-ul „aprobare” (câte un fișier pe propunere) trec în memoria rulării."""
    if not os.path.isdir(folder):
        return 0
    n = 0
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".json"):
            continue
        d = load_json(os.path.join(folder, fn), {}) or {}
        e = state.setdefault("aprobari", {}).get(d.get("token"))
        if e is not None:
            e.update({k: d[k] for k in ("stare", "decis", "de") if k in d})
            n += 1
        if remove:
            os.remove(os.path.join(folder, fn))
    return n


def _ask_token(state, kind):
    state["aprobari_n"] = state.get("aprobari_n", 0) + 1
    return f"{kind}{state['aprobari_n']}"


def ask_person(admin, state, p):
    """Propunerea unei persoane noi: mesaj cu Aprobă / Respinge. Întoarce True dacă a fost trimis."""
    tok = _ask_token(state, "p")
    text = fmt_proposed(p, buttons=True)
    mid = admin.ask(text, [[("✅ Aprobă monitorizarea", f"a:{tok}"), ("❌ Respinge", f"r:{tok}")]])
    if mid is None:
        return False
    state.setdefault("aprobari", {})[tok] = {"tip": "persoana", "nume": p["name"], "msg": mid, "text": text,
                                             "stare": "asteapta", "trimis": local().isoformat(timespec="minutes")}
    return True


def channel_card(ch, title, events):
    ex = "; ".join(f'<a href="{esc(e["item"].get("link", ""))}">„{esc(e["item"].get("title", "")[:110])}”</a>'
                   for e in events[:2])
    lv = " · ".join(f"<b>{k}</b> {v}" for k, v in NIVEL_SCURT.items())
    return (f"📡 <b>Sursă nouă propusă: <a href=\"https://t.me/{esc(ch)}\">@{esc(ch)}</a></b>"
            + (f" ({esc(title)})" if title and title.lower() != ch.lower() else "") + "\n"
            f"Canal găsit automat, cu {len(events)} {'postare relevantă' if len(events) == 1 else 'postări relevante'}"
            f"{': ' + ex if ex else ''}.\n"
            f"Îl aprobați ca sursă fixă? Dacă da, apăsați direct nivelul lui:\n{lv}\n" + nota_butoane())


def ask_channels(admin, state, found):
    """Câte un mesaj cu butoane pentru fiecare canal descoperit care n-a mai fost propus."""
    asked = {e.get("ch", "").lower() for e in state.get("aprobari", {}).values() if e["tip"] == "sursa"}
    by_ch = {}
    for e in found:
        ch = e["item"].get("tg") or ""
        if ch and ch.lower() not in asked:
            by_ch.setdefault(ch, []).append(e)
    n = 0
    for ch, evs in by_ch.items():
        title = (evs[0]["item"].get("outlet") or "").removeprefix("Telegram · ")
        tok = _ask_token(state, "s")
        text = channel_card(ch, title, evs)
        mid = admin.ask(text, [[(f"✅ {k}", f"{k}:{tok}") for k in NIVEL_SCURT], [("❌ Respinge", f"r:{tok}")]])
        if mid is not None:
            state.setdefault("aprobari", {})[tok] = {"tip": "sursa", "ch": ch, "titlu": title, "msg": mid, "text": text,
                                                     "stare": "asteapta", "trimis": local().isoformat(timespec="minutes")}
            n += 1
    return n


def ask_pending_persons(admin, state, auto):
    """Persoanele propuse care încă nu au mesaj cu butoane (inclusiv cele propuse înainte de 05.12.2026)."""
    asked = {norm(e.get("nume", "")) for e in state.get("aprobari", {}).values() if e["tip"] == "persoana"}
    return sum(ask_person(admin, state, p) for p in auto["propuse"] if norm(p["name"]) not in asked)


def _save_pretty(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def approve_channel(cfg, cfg_path, niv_path, state, ch, title, level):
    """Canalul devine sursă fixă (config.json → Telegram → channels) cu nivelul ales (niveluri_surse.json)."""
    global _NIV
    for c in (cfg, load_json(cfg_path, {})):
        src = next((s for s in c.get("sources", []) if s.get("type") == "telegram"), None)
        if src is None:
            continue
        if ch.lower() not in {x["ch"].lower() for x in src.setdefault("channels", [])}:
            src["channels"].append({"ch": ch, "title": title or ch, "aprobat": local().strftime("%Y-%m-%d")})
        if "respinse" in src:
            src["respinse"] = [x for x in src["respinse"] if x.lower() != ch.lower()]
        if c is not cfg:
            _save_pretty(cfg_path, c)
    niv = load_json(niv_path, None)
    if niv is not None:
        tg = niv.setdefault("telegram", {})
        for lvl in list(tg):
            tg[lvl] = [x for x in tg[lvl] if x.lower() != ch.lower()]
        tg.setdefault(level, []).append(ch)
        _save_pretty(niv_path, niv)
        _NIV = None
    state.get("tg_pool", {}).pop(ch.lower(), None)


def reject_channel(cfg, cfg_path, state, ch):
    """Canalul respins nu mai e citit și nu mai e propus (config.json → Telegram → respinse)."""
    for c in (cfg, load_json(cfg_path, {})):
        src = next((s for s in c.get("sources", []) if s.get("type") == "telegram"), None)
        if src is None:
            continue
        if ch.lower() not in {x.lower() for x in src.setdefault("respinse", [])}:
            src["respinse"].append(ch)
        if c is not cfg:
            _save_pretty(cfg_path, c)
    state.get("tg_pool", {}).pop(ch.lower(), None)


def read_presses(admin, state):
    """Apăsările de butoane din canalul de ciorne, de la rularea precedentă: {token: (alegere, cine)}."""
    if admin is None or admin.dry or INSTANT[0]:
        return {}  # cu webhook (Cloudflare) apăsările nu mai vin prin getUpdates
    ups = admin.api("getUpdates", {"offset": state.get("tg_offset", 0), "timeout": 0,
                                   "allowed_updates": ["callback_query"]})
    if ups is None:
        if "409" in getattr(admin, "last_error", ""):
            print("Butoanele nu pot fi citite: botul are un webhook setat (getUpdates refuzat).", file=sys.stderr)
        return {}
    out = {}
    for u in ups:
        state["tg_offset"] = max(state.get("tg_offset", 0), u["update_id"] + 1)
        cq = u.get("callback_query") or {}
        chat = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
        if chat != str(admin.chat_id) or ":" not in (cq.get("data") or ""):
            continue  # doar butoanele din canalul de ciorne
        choice, tok = cq["data"].split(":", 1)
        who = (cq.get("from") or {}).get("first_name") or ""
        out[tok] = (choice, who)  # ultima apăsare câștigă
    return out


def apply_presses(admin, state, auto, cfg, cfg_path, niv_path, presses):
    """Aplică alegerile și schimbă mesajele (fără butoane, cu decizia). Întoarce rândurile pentru jurnal."""
    log = []
    pending = state.setdefault("aprobari", {})
    stamp = local().strftime("%d.%m.%Y %H:%M")
    for tok, (choice, who) in presses.items():
        e = pending.get(tok)
        if not e or e["stare"] != "asteapta":
            continue
        if e["tip"] == "persoana":
            name = e["nume"]
            if choice == "a":
                if norm(name) not in {norm(x) for x in auto["aprobate"]}:
                    auto["aprobate"].append(name)
                verdict = "✅ <b>Aprobată</b>: intră în monitorizare"
            elif choice == "r":
                if norm(name) not in {norm(x) for x in auto["excluse"]}:
                    auto["excluse"].append(name)
                verdict = "❌ <b>Respinsă</b>: nu va mai fi propusă"
            else:
                continue
            save_json(os.path.join(DATA, "persoane_auto.json"), auto)
        else:
            ch = e["ch"]
            if choice in NIVEL_SCURT:
                approve_channel(cfg, cfg_path, niv_path, state, ch, e.get("titlu", ""), choice)
                verdict = f"✅ <b>Aprobată ca {choice}</b> ({NIVEL_SCURT[choice]}): devine sursă fixă"
            elif choice == "r":
                reject_channel(cfg, cfg_path, state, ch)
                verdict = "❌ <b>Respinsă</b>: canalul nu mai este citit și nu mai e propus"
            else:
                continue
        e.update({"stare": choice, "decis": local().isoformat(timespec="minutes"), "de": who})
        base = e["text"].split("\n<i>Alegerea se aplică")[0].split("\n<i>După apăsare")[0]
        admin.edit(e["msg"], base + f"\n\n{verdict} · {stamp}" + (f" ({esc(who)})" if who else ""))
        log.append(f"{e.get('nume') or '@' + e['ch']}: {choice}")
    return log


# ───────────────────────── program principal ─────────────────────────

def arhiveaza_postari(texte, now=None):
    """Textul fiecărui mesaj trimis în canalul public, în data/postari/AAAA-LL.jsonl (un rând JSON pe mesaj)."""
    now = now or local()
    d = os.path.join(DATA, "postari")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, now.strftime("%Y-%m") + ".jsonl"), "a", encoding="utf-8") as f:
        for t in texte:
            f.write(json.dumps({"ts": now.strftime("%Y-%m-%d %H:%M"), "text": t}, ensure_ascii=False) + "\n")


def error_alerts(state, report, repeat_hours=24):
    """O sursă care cade e semnalată o singură dată (și reamintită o dată pe zi cât timp rămâne căzută);
    când își revine, se trimite „și-a revenit”. Întoarce textul alertei sau ""."""
    now = dt.datetime.now(dt.timezone.utc)
    known = state.setdefault("source_errors", {})
    lines_new, lines_ok = [], []
    current = {}
    for r in report:
        label = r[2:].split(":", 1)[0]
        if r.startswith("⚠"):
            current[label] = r
        elif r.startswith("✓") and label in known:
            lines_ok.append(f"✅ {esc(label)}: funcționează din nou.")
            del known[label]
    for label, r in current.items():
        last = known.get(label)
        if not last or now - dt.datetime.fromisoformat(last) >= dt.timedelta(hours=repeat_hours):
            lines_new.append(esc(r) + (" <i>(problema continuă)</i>" if last else ""))
            known[label] = now.isoformat()
    parts = []
    if lines_new:
        parts.append("⚠ <b>Monitorizare: surse cu probleme</b>\n" + "\n".join(lines_new))
    if lines_ok:
        parts.append("\n".join(lines_ok))
    return "\n\n".join(parts)


def health_alerts(state, cfg, now=None):
    """Semnale despre automatizare, pentru chatul de administrare:
    - au fost ratate rulări (de la rularea precedentă au trecut mai mult de `max_gap_hours` ore);
    - cheia GitHub folosită de cron-job.org expiră curând (`cron_key_expires`, AAAA-LL-ZZ).
    Întoarce lista de mesaje (fiecare trimis o singură dată)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    last = state.get("last_run")
    gap = cfg.get("max_gap_hours", 11)
    if last:
        hours = (now - dt.datetime.fromisoformat(last)).total_seconds() / 3600
        if hours > gap:
            out.append(f"⏰ <b>Monitorizare: rulări ratate</b>\nRularea precedentă a fost acum {hours:.0f} ore "
                       f"({esc(local(dt.datetime.fromisoformat(last)).strftime('%d.%m %H:%M'))}). Probabil cron-job.org nu a "
                       "pornit rulările: verificați acolo „History” și dacă cheia GitHub mai e valabilă (vezi GHID_CRON.md).")
    state["last_run"] = now.isoformat(timespec="seconds")
    exp = cfg.get("cron_key_expires")
    if exp:
        left = (dt.date.fromisoformat(exp) - local(now).date()).days
        if left <= 14 and state.get("key_warned") != local(now).date().isoformat() and (left in (14, 7, 3, 1) or left <= 0):
            state["key_warned"] = local(now).date().isoformat()
            when = "a expirat" if left < 0 else ("expiră azi" if left == 0 else f"expiră peste {left} {'zi' if left == 1 else 'zile'}")
            out.append(f"🔑 <b>Cheia GitHub pentru cron-job.org {when}</b> ({esc(exp)}).\nFără ea monitorizarea nu mai pornește "
                       "automat. Faceți o cheie nouă (GHID_CRON.md, partea A), puneți-o în cron-job.org și scrieți noua dată "
                       "de expirare la „cron_key_expires” în config.json.")
    out += review_alerts(state, now)
    return out


def review_alerts(state, now=None, path=None):
    """Persoanele conexe (nesancționate) și organizațiile monitorizate au o dată de revizuire (protecția datelor):
    de la acea dată, o dată pe săptămână, un memento în chatul de administrare să se decidă dacă rămân monitorizate."""
    now = now or dt.datetime.now(dt.timezone.utc)
    paths = [path] if path else [os.path.join(HERE, "site", "continut", f) for f in ("conexe.json", "organizatii.json")]
    conexe = []
    for path in paths:
        try:
            conexe += load_json(path, []) or []
        except ValueError:
            continue
    today, out = local(now).date(), []
    warned = state.setdefault("review_warned", {})
    for c in conexe:
        rev = c.get("revizuire")
        try:
            due = rev and dt.date.fromisoformat(rev) <= today
        except ValueError:
            continue
        last = warned.get(c.get("id"))
        if due and (not last or (today - dt.date.fromisoformat(last)).days >= 7):
            warned[c["id"]] = today.isoformat()
            org = bool(c.get("organizatie"))
            out.append(f"🗓 <b>Revizuire {'organizație' if org else 'persoană conexă'}: {esc(c.get('nume', c.get('id')))}</b> (termen {esc(rev)}).\n"
                       + ("Mai e justificată monitorizarea? Dacă legăturile cu persoanele din registru au dispărut, spuneți-i lui Claude să o scoată; "
                          "altfel, să mute data „revizuire” din site/continut/organizatii.json cu 6 luni." if org else
                          "Mai e justificată monitorizarea? Dacă legătura a dispărut sau persoana a fost achitată definitiv, "
                          "spuneți-i lui Claude să o scoată; altfel, să mute data „revizuire” din site/continut/conexe.json cu 6 luni."))
    return out


def feed_health(src, state, runs=3):
    """Un flux RSS care nu răspunde la `runs` rulări la rând devine alertă separată (restul sursei merge mai departe)."""
    label = f"{src['label']} · fluxuri"
    bad = [u for u, n in state.get("rss:" + src["key"], {}).get("feed_errors", {}).items() if n >= runs]
    if not bad:
        return f"✓ {label}: toate răspund"
    names = ", ".join(sorted({urllib.parse.unquote_plus(re.sub(r".*[?&]q=([^&]+).*", r"\1", u))[:40] if "q=" in u
                              else domain(u) for u in bad}))[:200]
    return f"⚠ {label}: {len(bad)} {'flux nu răspunde' if len(bad) == 1 else 'fluxuri nu răspund'} de cel puțin {runs} rulări ({names})"


def fix_chat_id(v):
    v = str(v or "").strip()
    if v.isdigit() and v.startswith("100") and len(v) >= 13:
        v = "-" + v  # ID-urile de canal au forma -100…; minusul se pierde ușor la copiere
    return v


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


LOST_20261203 = {'https://news.google.com/rss/articles/CBMiowFBVV95cUxQODQ4NUtXb21oSlBfZ08xSVdzdVl2c3JnTk5HeTdBaWNrUzFYYXdxV2lQT1ZScHkyeHJkLTZVNHlTa0d3MF9IVm50ajdmay10WUJBaGxoZmNDZ3I4RWw1bWxuOGNhVXZBMUhYaXB4Y1lQYkJidk8xWkNGNGZpb2t5cVNpcURwY1I5S21tRHEzNGpPMm5yM1hNLWYzdlhGSjg4QUNB?oc=5'}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--persons", default=os.path.join(HERE, "persons.json"))
    ap.add_argument("--state", default=os.path.join(HERE, "state", "state.json"))
    ap.add_argument("--only", help="rulează doar sursele cu aceste chei (separate prin virgulă)")
    ap.add_argument("--dry-run", action="store_true", help="nu trimite în Telegram, doar afișează")
    ap.add_argument("--test-telegram", action="store_true", help="trimite un mesaj de test și iese")
    ap.add_argument("--monthly", nargs="?", const="auto", help="sumarul lunar: implicit luna precedentă; AAAA-LL = o lună anume; 30z = ultimele 30 de zile")
    ap.add_argument("--publish", action="store_true", help="publică în canal ultima ciornă de sumar nepublicată")
    ap.add_argument("--force", action="store_true", help="cu --publish: publică și dacă perioada a mai fost publicată")
    ap.add_argument("--aplica", nargs=3, metavar=("PROPUNERE", "ALEGERE", "CINE"),
                    help="aplică o apăsare de buton (workflow-ul „aprobare”, pornit de programul Cloudflare)")
    ap.add_argument("--no-backfill", action="store_true", help="sumarul nu mai caută știrile lipsă din perioadă")
    a = ap.parse_args()

    cfg = load_json(a.config, {})
    global TZ
    TZ = ZoneInfo(cfg.get("timezone", "Europe/Chisinau"))
    global LIST_PUBLISH_MAX_DAYS
    LIST_PUBLISH_MAX_DAYS = cfg.get("list_publish_max_days", LIST_PUBLISH_MAX_DAYS)
    global CANAL_DOAR_SANCTIUNI
    CANAL_DOAR_SANCTIUNI = cfg.get("canal_doar_sanctiuni", True)
    persons = load_json(a.persons, [])
    state = load_json(a.state, {})
    admin_id = fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
    outbox = os.environ.get("MONITOR_OUTBOX") or os.path.join(HERE, "outbox")
    admin = Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), admin_id, a.dry_run, outbox) if admin_id else None
    auto = load_auto()
    decided = []
    dec_dir = os.path.join(os.path.dirname(os.path.abspath(a.state)), "decizii")
    if a.aplica:  # workflow-ul „aprobare”: o singură apăsare, primită imediat prin programul Cloudflare
        tok, choice, who = a.aplica
        if not (re.fullmatch(r"[ps]\d{1,6}", tok) and re.fullmatch(r"a|r|A[1-5]", choice)):
            sys.exit(f"Apăsare necunoscută: {tok} {choice}")
        merge_decisions(state, dec_dir, remove=False)
        INSTANT[0] = True
        log = apply_presses(admin, state, auto, cfg, a.config, NIVELURI, {tok: (choice, who[:60])})
        if log:
            os.makedirs(dec_dir, exist_ok=True)
            e = state["aprobari"][tok]
            save_json(os.path.join(dec_dir, tok + ".json"),
                      {"token": tok, "stare": e["stare"], "decis": e["decis"], "de": e.get("de", "")})
        print("Aplicat: " + ("; ".join(log) or "nimic (propunere necunoscută sau deja decisă)"))
        sys.exit(0)
    if not (a.test_telegram or a.publish or a.monthly):
        try:
            merge_decisions(state, dec_dir, remove=False)  # fișierele se șterg doar odată cu salvarea memoriei
            detect_instant(admin, state)
        except Exception as e:  # noqa: BLE001
            print(f"⚠ Deciziile din butoane: {e}", file=sys.stderr)
        # butoanele Aprobă / Respinge / A1–A5 apăsate în canalul de ciorne de la rularea precedentă
        try:
            decided = apply_presses(admin, state, auto, cfg, a.config, NIVELURI, read_presses(admin, state))
        except Exception as e:  # noqa: BLE001
            print(f"⚠ Aprobările prin butoane: {e}", file=sys.stderr)
        if decided:
            print("Aprobări din canalul de ciorne: " + "; ".join(decided))
    activated = apply_approvals(auto)
    if activated:
        save_json(os.path.join(DATA, "persoane_auto.json"), auto)
    excluded = {norm(x) for x in auto["excluse"]}
    persons += [p for p in auto["persoane"] if norm(p["name"]) not in excluded]
    matcher = Matcher(persons)
    set_name_tokens(persons)
    chat_id = fix_chat_id(os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id"))
    tg = Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), chat_id, a.dry_run, outbox)

    if a.test_telegram:
        ok = tg.send("✅ Monitorizare sancțiuni RM: conexiune la canal verificată.")
        sys.exit(0 if ok else 1)

    if a.publish:
        sys.exit(0 if publish_draft(tg, force=a.force) else 1)

    if a.monthly:
        ok = monthly_report(a.monthly, matcher, state, cfg, tg, backfill=not a.no_backfill, admin=admin)
        print(f"Sumar {a.monthly}: {'trimis' if ok else 'eroare la trimitere'}")
        sys.exit(0 if ok else 1)

    # reparație unică (03.12.2026): știrea reținută de rularea de la 12:15 în care „Știri (RO)” a căzut
    # (persoana A01 cu număr-text) nu a fost publicată; o scoatem din memorie ca să fie reluată
    if "repar-20261203" not in state.setdefault("reparatii", []):
        state["recent_news"] = [r for r in state.get("recent_news", []) if r.get("link") not in LOST_20261203]
        state["reparatii"].append("repar-20261203")
    # 09.12.2026: știrea TV8 despre litigiul mitropoliilor a fost atribuită greșit lui Plahotniuc (căutare Google News);
    # nu mai e a lui, ca să nu țină loc de „același eveniment” pentru știrile reale ale altor persoane
    if "repar-20261209-mitropolii" not in state["reparatii"]:
        for r in state.get("recent_news", []):
            if "litigiul dintre două mitropolii" in r.get("title", "") and r.get("persons") == [17]:
                r["persons"] = []
        state["reparatii"].append("repar-20261209-mitropolii")
    # 11.12.2026: cei doi omonimi „KALININ” de pe lista SUA (n. 1983, id 50294; n. 1974, id 50949) au fost trecuți greșit
    # în dosarul fișei 42 (Alexandr Kalinin, n. 16.02.1977); îi scoatem o singură dată
    if "repar-20261211-kalinin" not in state["reparatii"]:
        try:
            _bad = ("Details.aspx?id=50294", "Details.aspx?id=50949")
            _pth = os.path.join(DATA, "mentiuni", "42-alexandr-kalinin.json")
            _lst = load_json(_pth, None)
            if _lst is not None:
                _new = [x for x in _lst if not any(b in (x.get("link") or "") for b in _bad)]
                if len(_new) != len(_lst):
                    save_json(_pth, _new)
                    write_mentions_md("42-alexandr-kalinin", "Alexandr Kalinin", _new)
            state["reparatii"].append("repar-20261211-kalinin")
        except Exception as e:  # noqa: BLE001
            print(f"⚠ Reparația Kalinin: {e}", file=sys.stderr)
    only = set(a.only.split(",")) if a.only else None
    all_events, report = [], []
    for src in cfg.get("sources", []):
        if not src.get("enabled", True) or (only and src["key"] not in only):
            continue
        before = list(state.get("recent_news", []))
        try:
            ev, note = RUNNERS[src["type"]](src, matcher, state)
            all_events += ev
            report.append(f"✓ {src['label']}: {note}")
            if src["type"] in ("rss", "telegram"):
                report.append(feed_health(src, state))
        except Exception as e:  # noqa: BLE001
            # sursa a căzut la mijloc: uităm și știrile reținute până la eroare, altfel ar fi socotite
            # „deja publicate” și s-ar pierde; articolele ei sunt reluate la rularea următoare
            state["recent_news"] = before
            report.append(f"⚠ {src['label']}: {e}"[:300])
    print("\n".join(report))

    for e in all_events:  # unde există originalul românesc al aceleiași știri, se publică acela în locul traducerii
        alt = (e.get("rec") or {}).pop("ro_alt", None)
        if alt and e["type"] == "news":
            it = e["item"]
            moved = {"outlet": it.get("outlet") or source_outlet(it.get("title_orig", "")), "link": it.get("link", "")}
            for k in ("title_orig", "translated", "article", "primary"):
                it.pop(k, None)
            it.update(alt)
            rec = e["rec"]
            rec.update({"title": alt["title"], "link": alt["link"], "outlet": alt["outlet"],
                        "tokens": sorted(title_tokens(alt["title"]))})
            rec.pop("translated", None)
            rec["also"] = [o for o in rec.get("also", []) if o != alt["outlet"]] + [moved["outlet"]]
            rec["also_links"] = [x for x in rec.get("also_links", []) if x.get("link") != alt["link"]] + [moved]
    news = [e for e in all_events if e["type"] == "news" and not e.get("quiet")]
    enrich_primary(news, limit=cfg.get("primary_lookups_per_run", 25))
    unnamed = verify_search_hits(all_events, matcher)
    if unnamed:
        print(f"Știri oprite (persoana nu e numită în articol, nici în canal, nici în dosar): {unnamed}")
        for e in all_events:
            if e.get("quiet") == "fara_mentiune":
                print(f"  · {e['item'].get('title', '')[:90]}")
    # 04.12.2026: în canal doar știrile zilei (publicate în ultimele `publish_max_hours` ore, după data reală
    # din pagina articolului); cele vechi readuse de Google merg doar în dosare
    old_n = mark_stale(all_events, cfg.get("publish_max_hours", 24))
    if old_n:
        print(f"Știri vechi oprite (doar în dosare): {old_n}")
        for e in all_events:
            if e.get("stale"):
                print(f"  · {e['stale']}: {e['item'].get('title', '')[:90]}")
    # 04.12.2026: sursa trebuie să răspundă; altfel altă publicație cu aceeași știre, altfel doar în dosar
    gone = ensure_sources(all_events)
    if gone:
        print(f"Știri oprite (sursa nu răspunde, fără alternativă): {gone}")
    news = [e for e in news if not e.get("quiet")]
    try:  # titluri rescrise neutru + descriere narativă (stil „Onest Light”) și evaluarea RAV a rulării
        run_rav = onest_apply([e for e in all_events if not e.get("quiet")], matcher, state, cfg)
    except Exception as e:  # noqa: BLE001
        run_rav = None
        report.append(f"⚠ Rescrierea titlurilor: {e}"[:300])
    monitor_fmt = cfg.get("format_canal", "monitor") == "monitor"
    lista_fmt = cfg.get("format_canal", "monitor") == "lista"
    subjects, lines = [], []
    try:
        if lista_fmt:  # 11.12.2026: câte un rând pe știre (model RadarPolitic)
            lines, short_rav = line_apply([e for e in all_events if not e.get("quiet")], matcher, state, cfg)
            run_rav = short_rav if cfg.get("rav_canal", False) else None
        elif monitor_fmt:  # 11.12.2026: subiecte tematice scurte, ca la Monitorul de securitate națională
            subjects, short_rav = subject_apply([e for e in all_events if not e.get("quiet")], matcher, state, cfg)
            if short_rav:
                run_rav = short_rav
        else:  # 08.12.2026: un paragraf narativ pe persoană (cu organizațiile ei), hyperlinkuri în text
            group_apply([e for e in all_events if not e.get("quiet")], matcher, state, cfg)
    except Exception as e:  # noqa: BLE001
        report.append(f"⚠ Paragrafele / subiectele din canal: {e}"[:300])
    unlinked = drop_unlinked(all_events, matcher)
    if unlinked:
        print(f"Știri oprite (textul nu arată o legătură cu persoana): {unlinked}")
        for e in all_events:
            if e.get("quiet") == "fara_legatura":
                print(f"  · {e['item'].get('title', '')[:90]}")
        news = [e for e in news if not e.get("quiet")]
        if not news or says_no_link(" ".join((run_rav or {}).values()) if isinstance(run_rav, dict) else ""):
            run_rav = None  # evaluarea RAV a fost scrisă și despre știrea oprită
    claude_record(state)  # costul estimat al apelurilor Claude, pentru bugetul lunar (claude_buget_lunar_usd)
    for e in news:
        e["text"] = fmt_news(e, matcher)
    try:
        record_mentions(all_events, matcher)
        tr = translate_mentions(state, matcher, cfg.get("translations_per_run", 25))
        if tr:
            print(f"Dosare: {tr} titluri vechi traduse în română")
        removed = clean_mentions(matcher)
        if removed:
            print(f"Dosare curățate: {removed} rânduri scoase (dubluri sau potriviri greșite)")
        fixed, tried = repair_links(cfg.get("link_repairs_per_run", 80))
        if tried:
            print(f"Linkuri Google reparate în dosare: {fixed} din {tried} încercate")
        if refresh_report_links():
            print("Sumarele salvate au primit linkurile reparate")
    except Exception as e:  # noqa: BLE001
        report.append(f"⚠ Dosarele de mențiuni: {e}"[:300])
    try:
        for p in activated:
            all_events.append({"type": "auto", "persons": [], "text": fmt_activated(p)})
        proposed = promote_candidates(state, matcher, cfg)
        if admin:  # fiecare persoană propusă: mesaj separat cu Aprobă / Respinge (o singură dată)
            ask_pending_persons(admin, state, load_auto())
        elif proposed:  # fără canal de ciorne: propunerile nu se publică nicăieri, rămân doar în fișier
            print(f"{len(proposed)} propuneri noi în data/persoane_auto.json (fără admin_chat_id nu se trimit)")
    except Exception as e:  # noqa: BLE001
        report.append(f"⚠ Extinderea automată: {e}"[:300])

    stamp = local().strftime("%d.%m.%Y %H:%M")
    footer = "\n\n<i>" + esc(cfg.get("footer", "")) + "</i>" if cfg.get("footer") else ""
    order = {"list": 0, "page": 1, "auto": 2, "news": 3}
    ident = [e for e in all_events if e.get("quiet") == "identitate"]
    if ident:  # 11.12.2026: potriviri din liste cu identitate neconfirmată / omonimi: doar în canalul de ciorne
        msg = "🔎 <b>Liste de sancțiuni: de verificat (nepublicat în canal)</b>\n\n" + "\n\n".join(e["text"] for e in ident)
        if admin:
            admin.send(msg)
        else:
            print(re.sub(r"<[^>]+>", "", msg))
    found = [e for e in all_events if e.get("quiet") == "descoperit"]
    if found and admin:  # canalele descoperite automat: doar în canalul de ciorne, până le aprobați
        admin.send(discovered_message(found, matcher))
        ask_channels(admin, state, found)  # câte un mesaj cu butoane pentru fiecare canal nou
    before_filter = all_events
    all_events = [e for e in all_events if not e.get("quiet")]  # postările din canale proprii fără legătură cu sancțiunile: doar în dosare
    all_events.sort(key=lambda e: order.get(e["type"], 9))
    sent_ok = True
    if all_events:
        if cfg.get("mode", "digest") == "individual":
            for e in all_events:
                it = e.get("item") or {}
                sent_ok &= tg.send(e["text"] + footer, image_url=image_page([it.get("article") or it.get("link")])
                                   if e["type"] == "news" else None)
        else:
            img = image_page([e["item"].get("article") or e["item"].get("link") for e in all_events if e["type"] == "news"])
            if lista_fmt:  # 11.12.2026: câte un rând pe știre, 🤝 linkul canalului la final
                header = (f"⚖️ <b>{esc(cfg.get('titlu_canal', 'Monitorul sancțiunilor RM'))}</b> · {local():%d.%m.%Y}"
                          if cfg.get("antet_canal", True) else "")
                text = lista_message(all_events, header, matcher, lines, run_rav, cfg.get("link_canal", ""))
                img_groups = [{"events": x["events"]} for x in lines] + news_groups(
                    [e for e in all_events if e["type"] == "news"])
            elif monitor_fmt:  # antetul ca la Monitorul de securitate: „⚖️ Monitorul sancțiunilor RM · 11.12.2026”
                header = f"⚖️ <b>{esc(cfg.get('titlu_canal', 'Monitorul sancțiunilor RM'))}</b> · {local():%d.%m.%Y}"
                # 11.12.2026 (cerut de utilizatoare): ca în modelul „Monitor de securitate națională” — fără nota de final
                # și fără „➕ Încă N noutăți” (config „nota_final_canal”, „rest_pe_site_canal” le readuc)
                text = monitor_message(all_events, header, footer if cfg.get("nota_final_canal", False) else "",
                                       matcher, subjects, run_rav, rest_line=cfg.get("rest_pe_site_canal", False))
                img_groups = [{"events": s["events"]} for s in subjects] + news_groups(
                    [e for e in all_events if e["type"] == "news"])
            else:
                header = f"🔔 <b>Sancțiuni RM: {len(all_events)} {'noutate' if len(all_events) == 1 else 'noutăți'}</b> · {stamp}"
                # un singur mesaj pe rulare (fără „(cont.)”): vezi digest_message
                text = digest_message(all_events, header, footer, matcher, tail=rav_block(run_rav))
                img_groups = news_groups([e for e in all_events if e["type"] == "news"])
            pic = None
            if cfg.get("imagine_principala", True):  # 09.12.2026: imaginea celei mai importante știri
                try:
                    pic = main_image(img_groups)
                except Exception as e:  # noqa: BLE001
                    print(f"Imaginea știrii principale: {e}", file=sys.stderr)
                print("Imaginea știrii principale: " + (pic["img"] if pic else "negăsită (mesaj fără fotografie)"))
            sent_ok &= tg.send_with_photo(text, pic, matcher, fallback_url=img)
    elif admin and cfg.get("nota_fara_noutati", True):
        admin.send(quiet_run_message(before_filter, report, stamp))
    errors = [r for r in report if r.startswith("⚠")]
    for msg in health_alerts(state, cfg):
        (admin or tg).send(msg)
    if cfg.get("report_errors", True):
        alerts = error_alerts(state, report)
        if alerts:
            (admin or tg).send(alerts)

    ids = [i for i in tg.sent_ids if i]
    if ids:  # 09.12.2026: ultimele mesaje din canalul public, ca o postare greșită să poată fi ștearsă (sterge_postare.py)
        state["postari_canal"] = (state.get("postari_canal", []) + [{"id": i, "ts": local().strftime("%Y-%m-%d %H:%M")} for i in ids])[-200:]
    if tg.sent_texts:  # 11.12.2026: arhiva textelor din canalul public (o verifică analiza/verificare_reguli.py, fără AI)
        try:
            arhiveaza_postari(tg.sent_texts)
        except Exception as e:  # noqa: BLE001
            print(f"⚠ Arhiva postărilor: {e}", file=sys.stderr)
    if sent_ok:  # dacă trimiterea a eșuat, nu salvăm starea, ca să reîncercăm data viitoare
        try:
            merge_decisions(state, dec_dir)  # deciziile venite între timp intră și ele, apoi fișierele se șterg
        except Exception as e:  # noqa: BLE001
            print(f"⚠ Deciziile din butoane: {e}", file=sys.stderr)
        os.makedirs(os.path.dirname(a.state), exist_ok=True)
        tmp = a.state + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, a.state)
    print(f"{len(all_events)} noutăți; stare {'salvată' if sent_ok else 'NEsalvată (eroare Telegram)'}")


if __name__ == "__main__":
    main()
