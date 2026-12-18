#!/usr/bin/env python3
"""Căutare zilnică (15:00, ora Chișinăului) a cetățenilor și firmelor din Republica Moldova sancționate internațional
care NU sunt încă în registru. Cerut de utilizatoare la 09.12.2026.

Ce face:
  1. Descarcă gratuit lista consolidată OpenSanctions („sanctions”), care adună zilnic listele OFICIALE:
     SUA (OFAC), UE, Regatul Unit, Canada, Elveția (SECO), ONU, Ucraina (CNSA), Australia, Japonia, Noua Zeelandă,
     Republica Moldova (lista de terorism) și altele. Nu sunt luate în calcul „sancțiunile” Rusiei, Chinei și Iranului
     (contra-sancțiuni împotriva oficialilor moldoveni) — vezi config.json → noi_sanctionati → seturi_excluse.
  2. Păstrează persoanele cu cetățenie/naționalitate RM și firmele înregistrate în RM, care nu sunt deja
     în registru (persoane sancționate, persoane conexe, organizații, persoane monitorizate).
  3. Pentru fiecare găsire trimite în canalul de CIORNE o propunere cu butoanele ✅ Aprob / ❌ Resping:
     „A fost identificată cetățeana RM X, născută la …, sancționată de … la …, în legătură cu …,
     conectată cu …” + linkul la sursa oficială. Textul în română e scris de Claude (plafon lunar),
     altfel după un șablon. NIMIC nu apare pe site sau în canalul public înainte de aprobare.
  4. La „Aprob” (workflow-ul „aprobare”, pornit de butoane): fișa OSINT intră pe site — registrul principal
     (persoane) sau „Organizații” (firme) — cu biografie, surse, linkuri interne, monitorizare în știri,
     și o fișă Word trimisă în canalul de ciorne. La „Resping”: nu mai este propusă niciodată.

Rulare:
  python3 noi_sanctionati.py                      căutarea zilnică (workflow „noi-sanctionati”)
  python3 noi_sanctionati.py --sursa f.json       din fișier local (FollowTheMoney, o entitate pe rând) — teste
  python3 noi_sanctionati.py --aplica p900001 a   aplică o apăsare (workflow „aprobare”), fără mesaje Telegram
  python3 noi_sanctionati.py --anunta p900001     după salvare: rescrie propunerea și trimite fișa Word
Dependențe: biblioteca standard; python-docx doar pentru fișa Word (opțional).
"""
import argparse
import datetime as dt
import difflib
import hashlib
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import monitor as M  # noqa: E402

SITE = os.environ.get("NOI_SITE") or os.path.join(HERE, "site")
CONT = os.path.join(SITE, "continut")
ROOT = os.environ.get("NOI_ROOT") or HERE  # persons.json, data/, state/ (în teste: un folder temporar)
STATE = os.path.join(ROOT, "state", "noi_sanctionati.json")
WORD_DIR = os.path.join(ROOT, "fise_word")
ADRESA = "https://monitor-sanctiuni.pages.dev"
INDEX = "https://data.opensanctions.org/datasets/latest/sanctions/index.json"
TOKEN_START = 900000  # butoanele folosesc „p900001”…: același format ca propunerile monitorului (programul Cloudflare
#                       acceptă doar p/s + cifre), dar alt interval, ca să nu se amestece cu propunerile de persoane

DEFAULTS = {
    "max_propuneri_zi": 5,     # din lista celor mai vechi (desemnări anterioare, încă nepropuse)
    "max_noi_zi": 15,          # desemnări apărute de la căutarea precedentă: toate, până la acest număr
    "buget_lunar_usd": 2.0,    # Claude (redactarea în română); peste plafon: șablon fără Claude
    "model": "claude-sonnet-5-5",
    "seturi_excluse": ["ru_mfa_sanctions", "cn_sanctions", "ir_sanctions"],
}

# Setul de date → (jurisdicția, în română; pagina oficială a listei). Ordinea contează pentru „sancționat de …”.
JURIS = [
    ("us_ofac_sdn", "SUA (OFAC)", "https://sanctionssearch.ofac.treas.gov/"),
    ("us_ofac_cons", "SUA (OFAC)", "https://sanctionssearch.ofac.treas.gov/"),
    ("us_", "SUA", "https://www.trade.gov/consolidated-screening-list"),
    ("eu_", "Uniunea Europeană", "https://www.sanctionsmap.eu/"),
    ("un_", "ONU (Consiliul de Securitate)", "https://main.un.org/securitycouncil/en/content/un-sc-consolidated-list"),
    ("gb_", "Regatul Unit", "https://www.gov.uk/government/publications/the-uk-sanctions-list"),
    ("ca_", "Canada", "https://www.international.gc.ca/world-monde/international_relations-relations_internationales/sanctions/consolidated-consolide.aspx"),
    ("ch_", "Elveția (SECO)", "https://www.sesam.search.admin.ch/sesam-search-web/pages/search.xhtml?lang=en"),
    ("ua_nsdc", "Ucraina (CNSA)", "https://drs.nsdc.gov.ua/"),
    ("ua_", "Ucraina", "https://fiu.gov.ua/"),
    ("au_", "Australia", "https://www.dfat.gov.au/international-relations/security/sanctions/consolidated-list"),
    ("jp_", "Japonia", "https://www.mof.go.jp/policy/international_policy/gaitame_kawase/gaitame/economic_sanctions/list.html"),
    ("nz_", "Noua Zeelandă", "https://www.mfat.govt.nz/en/countries-and-regions/europe/ukraine/russian-invasion-of-ukraine/sanctions"),
    ("md_", "Republica Moldova", "https://sis.md/"),
    ("fr_", "Franța", "https://gels-avoirs.dgtresor.gouv.fr/"),
    ("mc_", "Monaco", "https://geldefonds.gouv.mc/"),
    ("be_", "Belgia", "https://finance.belgium.be/en/treasury/financial-sanctions"),
    ("pl_", "Polonia", "https://www.gov.pl/web/mswia/lista-osob-i-podmiotow-objetych-sankcjami"),
    ("ee_", "Estonia", "https://www.vm.ee/en/international-sanctions"),
    ("lv_", "Letonia", "https://fid.gov.lv/"),
    ("lt_", "Lituania", "https://fntt.lrv.lt/"),
    ("cz_", "Cehia", "https://www.financnianalytickyurad.cz/"),
    ("ro_", "România", "https://www.onpcsb.ro/"),
    ("bg_", "Bulgaria", "https://www.mfa.bg/"),
]
TARI = {"ru": "Federația Rusă", "ua": "Ucraina", "ro": "România", "bg": "Bulgaria", "il": "Israel", "tr": "Turcia",
        "by": "Belarus", "kz": "Kazahstan", "us": "Statele Unite", "gb": "Regatul Unit", "de": "Germania", "ae": "Emiratele Arabe Unite"}
FTM_PERS = {"Person"}
FTM_ORG = {"Organization", "Company", "LegalEntity", "PublicBody"}
REL = {  # schema relației → (rolul A, rolul B, descrierea legăturii)
    "Ownership": ("owner", "asset", "proprietar / deținută"),
    "Directorship": ("director", "organization", "conducere"),
    "Family": ("person", "relative", "rudă"),
    "Associate": ("person", "associate", "asociat"),
    "UnknownLink": ("subject", "object", "legătură indicată de autoritate"),
    "Membership": ("member", "organization", "membru"),
    "Employment": ("employee", "employer", "angajat"),
    "Representation": ("agent", "client", "reprezentant"),
    "Succession": ("predecessor", "successor", "succesiune"),
}
LEGAL_FORMS = {"srl", "s r l", "sa", "s a", "ltd", "llc", "ooo", "ооо", "оао", "зао", "ао", "ics", "i c s", "i i", "ii",
               "inc", "lp", "llp", "gmbh", "co", "limited", "company", "societatea", "cu", "raspundere", "limitata",
               "общество", "с", "ограниченной", "ответственностью", "sc", "se", "ip", "î", "i"}


def today():
    return M.local().date()


def load(path, default):
    return M.load_json(path, default)


def save(path, obj, indent=1):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent)
        if indent == 2:
            f.write("\n")
    os.replace(tmp, path)


def E(s):
    return html.escape(str(s or ""), quote=True)


def fmt_date(v):
    """„2026-12-08” → „08.12.2026”; „1979” rămâne „1979”."""
    v = (v or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2}).*", v)
    if m:
        return f"{m.group(3)}.{m.group(2)}.{m.group(1)}"
    m = re.fullmatch(r"(\d{4})-(\d{2})", v)
    if m:
        return f"{m.group(2)}.{m.group(1)}"
    return v


def iso(v):
    m = re.match(r"(\d{4}-\d{2}-\d{2})", v or "")
    return m.group(1) if m else ""


# ───────────────────────── nume: cine e deja în registru ─────────────────────────

_CYR = M._CYR


def latin(s):
    s = M.norm(s)
    return "".join(_CYR.get(c, c) for c in s)


def name_key(s):
    """Numele ca mulțime ordonată de cuvinte, fără diacritice, în litere latine, fără forma juridică (SRL, ООО…)."""
    toks = [t for t in M.norm(s).split() if t not in LEGAL_FORMS]
    toks = [latin(t) for t in toks if t not in LEGAL_FORMS]
    # scrieri echivalente RO/RU: Romanovscaia ~ Romanovskaya, Chiril ~ Kiril
    out = []
    for t in toks:
        t = (t.replace("sch", "sk").replace("sc", "sk").replace("ck", "k").replace("c", "k").replace("y", "i")
             .replace("j", "i").replace("w", "v").replace("ph", "f").replace("kh", "h").replace("ts", "t")
             .replace("ii", "i").replace("ia", "a").replace("ea", "a").replace("iu", "u"))
        if len(t) >= 2:
            out.append(t)
    return " ".join(sorted(out))


def known_registry():
    """Toate numele deja în registru → (id, „persoana”/„organizatie”, nume afișat). Include variantele."""
    out = {}

    def add(n, pid, kind, shown):
        k = name_key(n)
        if k and k not in out:
            out[k] = (pid, kind, shown)

    for p in load(os.path.join(ROOT, "persons.json"), []) or []:
        for n in [p.get("name")] + list(p.get("variants") or []):
            add(n, p["id"], "persoana", p["name"])
    for c in load(os.path.join(CONT, "meta.json"), []) or []:
        add(c.get("nume"), c["id"], "persoana", c.get("nume"))
    for c in load(os.path.join(CONT, "conexe.json"), []) or []:
        add(c.get("nume"), c["id"], "persoana", c.get("nume"))
    for c in load(os.path.join(CONT, "organizatii.json"), []) or []:
        add(c.get("nume"), c["id"], "organizatie", c.get("nume"))
    auto = load(os.path.join(ROOT, "data", "persoane_auto.json"), {}) or {}
    for p in auto.get("persoane", []):
        for n in [p.get("name")] + list(p.get("variants") or []):
            add(n, p.get("id") or "", "organizatie" if p.get("organizatie") else "persoana", p.get("name"))
    return out


def find_known(names, known, threshold=0.9):
    """(id, tip, nume) dacă unul dintre nume e deja în registru (exact sau aproape la fel), altfel None."""
    keys = {name_key(n) for n in names if n}
    keys.discard("")
    for k in keys:
        if k in known:
            return known[k]
    for k in keys:
        if len(k) < 8 or " " not in k:
            continue  # un singur cuvânt (sau foarte scurt): doar potrivire exactă
        first = set(k.split())
        for kk, v in known.items():
            if first & set(kk.split()) and difflib.SequenceMatcher(None, k, kk).ratio() >= threshold:
                return v
    return None


# ───────────────────────── lista consolidată ─────────────────────────

def dataset_url(cfg):
    idx = json.loads(M.fetch(cfg.get("index", INDEX)))
    for r in idx.get("resources", []):
        if r.get("name") == "entities.ftm.json":
            return r["url"], idx.get("version", "")
    raise RuntimeError("index.json nu are entities.ftm.json")


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": M.UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(path, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)


def props(e, k):
    return [v for v in (e.get("properties") or {}).get(k, []) if isinstance(v, str)]


def p1(e, k):
    v = props(e, k)
    return v[0] if v else ""


def md_basis(e):
    """De ce entitatea ține de Republica Moldova (sau "" dacă nu ține). Doar cetățenia/naționalitatea pentru persoane,
    înregistrarea/țara pentru firme; locul nașterii singur nu ajunge (mulți cetățeni ruși s-au născut în RSS Moldovenească)."""
    sch = e.get("schema")
    has = lambda k: any(v.lower() == "md" for v in props(e, k))  # noqa: E731
    if sch in FTM_PERS:
        if has("citizenship"):
            return "cetățenie"
        if has("nationality"):
            return "naționalitate"
        return ""
    if sch in FTM_ORG:
        if has("jurisdiction") or has("mainCountry"):
            return "înregistrare"
        if has("country"):
            return "țară"
        if any(re.search(r"moldov|chi[sș]in[aă]u|кишин[её]в|молдов", a, re.I) for a in props(e, "address")):
            return "adresă"
    return ""


def active(sanctions):
    """Doar sancționați ACTIVI: respinge entitatea dacă toate sancțiunile ei (din seturile admise) au dată de sfârșit trecută
    (istorici, scoși de pe liste). Fără nicio sancțiune cunoscută sau cu cel puțin una fără sfârșit = activă."""
    live = [s for s in sanctions if s.get("seturi")]
    if not live:
        return True
    t = today().isoformat()
    return any(not s.get("sfarsit") or (iso(s["sfarsit"]) or "9999") >= t for s in live)


def scan(path, excluded_sets):
    """Citește fișierul FollowTheMoney (o entitate JSON pe rând) și întoarce (candidați, sancțiuni, relații, nume)."""
    cand, sanc, rels, names = {}, {}, [], {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            sch, eid = e.get("schema"), e.get("id")
            if not eid:
                continue
            if sch == "Sanction":
                for t in props(e, "entity"):
                    sanc.setdefault(t, []).append({
                        "autoritate": p1(e, "authority"), "program": p1(e, "program") or p1(e, "programId"),
                        "motiv": " ".join(props(e, "reason"))[:1500], "prevederi": " ".join(props(e, "provisions"))[:500],
                        "data": min([iso(x) for x in props(e, "startDate") + props(e, "listingDate") if iso(x)] or [""]),
                        "sfarsit": p1(e, "endDate"), "url": p1(e, "sourceUrl"),
                        "seturi": [d for d in e.get("datasets", []) if d not in excluded_sets],
                    })
                continue
            if sch in REL:
                a, b, label = REL[sch]
                for x in props(e, a):
                    for y in props(e, b):
                        rels.append((x, y, sch, p1(e, "role") or p1(e, "relationship") or ""))
                continue
            if sch in FTM_PERS or sch in FTM_ORG:
                names[eid] = (e.get("caption") or p1(e, "name"), sch, e.get("target", False))
                if md_basis(e):
                    datasets = [d for d in e.get("datasets", []) if d not in excluded_sets]
                    if datasets:
                        e["datasets"] = datasets
                        cand[eid] = e
    # ținta unei sancțiuni: marcată „target” sau cu subiectul „sanction”, ori cu o sancțiune (din seturile admise) pe numele ei
    cand = {k: e for k, e in cand.items()
            if e.get("target") or "sanction" in props(e, "topics")}  # 18.12.2026: fără țintă/subiect „sanction” = istoric (ex. Gavrilov, exclus 2016)
    cand = {k: e for k, e in cand.items() if active(sanc.get(k, []))}  # fără istorici (sancțiune încheiată)
    return cand, sanc, rels, names


def juris_of(ds):
    for pre, label, url in JURIS:
        if ds == pre or (pre.endswith("_") and ds.startswith(pre)) or ds.startswith(pre):
            return label, url
    return ds, ""


def other_role(sch, self_is_a):
    """Rolul CELUILALT în legătură, din perspectiva entității propuse."""
    roles = {"Ownership": ("firmă deținută", "proprietar"), "Directorship": ("organizație condusă", "conducător"),
             "Membership": ("organizație (e membru)", "membru"), "Employment": ("angajator", "angajat"),
             "Representation": ("client", "reprezentant"), "Succession": ("succesor", "predecesor")}
    if sch in roles:
        return roles[sch][0 if self_is_a else 1]
    return REL[sch][2]


def tidy(n):
    """„SAMSON, Alina” → „Alina Samson”; „Ion POPESCU” → „Ion Popescu”."""
    n = (n or "").strip()
    if "," in n and len(n.split(",")) == 2 and len(n) < 60:
        a, b = [x.strip() for x in n.split(",")]
        n = f"{b} {a}"
    return " ".join(w.title() if w.isupper() and len(w) > 3 and not re.search(r"\d", w) else w for w in n.split())


def build_record(e, sanc, rels, names, basis):
    """Înregistrarea completă a unei entități (salvată la propunere, ca aprobarea să nu mai descarce nimic)."""
    eid = e["id"]
    pers = e["schema"] in FTM_PERS
    s_list = [s for s in sanc.get(eid, []) if s["seturi"]]
    jur = []
    for s in s_list:
        for d in s["seturi"]:
            lab, url = juris_of(d)
            s.setdefault("jurisdictii", [])
            if lab not in s["jurisdictii"]:
                s["jurisdictii"].append(lab)
            s.setdefault("oficial", url)
    for d in e.get("datasets", []):
        lab, url = juris_of(d)
        if not url:  # set necunoscut (ex. „tw_shtc”, control de exporturi Taiwan): nu e o listă de sancțiuni cunoscută, nu se afișează codul
            continue
        if lab not in [j["nume"] for j in jur]:
            jur.append({"nume": lab, "url": url, "set": d})
    if any(j["nume"] == "SUA (OFAC)" for j in jur):  # „SUA (OFAC), SUA” → doar „SUA (OFAC)” (lista comercială repetă OFAC)
        jur = [j for j in jur if j["nume"] != "SUA"]
    links = []
    for a, b, sch, role in rels:
        other = b if a == eid else (a if b == eid else None)
        if other and other in names and other != eid:
            nm, osch, tgt = names[other]
            desc = other_role(sch, a == eid)
            links.append({"id": other, "nume": nm, "tip": "persoana" if osch in FTM_PERS else "organizatie",
                          "legatura": desc, "rol": role, "sanctionat": bool(tgt)})
    seen, uniq = set(), []
    for l in links:
        if l["id"] not in seen:
            seen.add(l["id"])
            uniq.append(l)
    allnames = props(e, "name")
    aliases = [a for a in props(e, "alias") + props(e, "weakAlias") + props(e, "previousName") if a not in allnames]
    dates = sorted(s["data"] for s in s_list if s["data"])
    return {
        "id": eid, "tip": "persoana" if pers else "organizatie", "baza_md": basis,
        "nume": e.get("caption") or (allnames[0] if allnames else eid), "nume_lista": allnames[:4], "alias": aliases[:10],
        "nastere": [fmt_date(x) for x in props(e, "birthDate")][:2], "loc_nastere": props(e, "birthPlace")[:2],
        "gen": p1(e, "gender"), "cetatenie": sorted(set(props(e, "citizenship") + props(e, "nationality"))),
        "functii": props(e, "position")[:4], "note": " ".join(props(e, "notes"))[:1500],
        "acte": sorted(set(props(e, "passportNumber") + props(e, "idNumber")))[:4],
        "inregistrare": sorted(set(props(e, "registrationNumber") + props(e, "taxNumber") + props(e, "innCode")
                                   + props(e, "ogrnCode")))[:4],
        "infiintare": fmt_date(p1(e, "incorporationDate")), "adresa": props(e, "address")[:2],
        "surse_web": props(e, "sourceUrl")[:4] + props(e, "website")[:2],
        "sanctiuni": s_list[:12], "jurisdictii": jur, "legaturi": uniq[:15],
        "prima_desemnare": dates[0] if dates else "", "ultima_desemnare": dates[-1] if dates else "",
        "vazut_prima_data": iso(e.get("first_seen")), "opensanctions": f"https://www.opensanctions.org/entities/{eid}/",
    }


# ───────────────────────── redactarea în română ─────────────────────────

SYSTEM = """Ești analist OSINT și redactezi în limba română, pentru un registru privat al persoanelor sancționate legate de Republica Moldova.
Primești datele unei înregistrări din listele OFICIALE de sancțiuni (în engleză sau altă limbă). Reguli:
- Folosești DOAR informațiile primite. Nu adaugi fapte, date, legături sau calificative care nu sunt în date.
- Motivarea aparține autorității care a sancționat: formulezi „potrivit …”, „autoritatea afirmă că …”; nu scrii nimic ca fapt dovedit.
- Nu scrii că persoana a fost condamnată sau achitată; nu scrii despre căi de atac.
- La sancțiunile Ucrainei, decizia aparține Consiliului Securității Naționale și Apărării (CNSA) și intră în vigoare prin decret prezidențial; autoritatea din listă (de ex. Serviciul de Securitate al Ucrainei) este doar cea care a propus-o. Nu scrii „aplicată de Serviciul de Securitate”.
- Numele persoanelor din Republica Moldova le scrii în grafia românească obișnuită în Moldova (ex. „Romanovscaia”, nu „Romanovskaya”; „Chiril”, nu „Kirill”), dacă e clar; altfel păstrezi forma din listă.
- Ton neutru, sobru, propoziții scurte; fără emoji."""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["nume_ro", "gen", "in_legatura_cu", "motivare_ro", "rezumat", "categorie", "descriere"],
    "properties": {
        "nume_ro": {"type": "string", "description": "numele complet, Prenume Nume, grafie românească"},
        "gen": {"type": "string", "enum": ["f", "m", "necunoscut", "organizatie"]},
        "in_legatura_cu": {"type": "string", "description": "complement scurt (≤ 25 de cuvinte) după „în legătură cu”, atribuit autorității"},
        "motivare_ro": {"type": "string", "description": "traducerea fidelă a motivării oficiale (toate autoritățile), ≤ 1500 de caractere; gol dacă lipsește"},
        "rezumat": {"type": "string", "description": "1–2 propoziții pentru cardul din registru (≤ 300 de caractere): cine e, cine a sancționat și când"},
        "categorie": {"type": "string", "description": "eticheta scurtă a categoriei, ex. „Desemnare SUA (Iran)”, „Desemnare UE (Moldova)”, „Desemnare Ucraina”"},
        "descriere": {"type": "string", "description": "o linie despre cine e (funcție, activitate), din date; ex. „Cetățeană a Republicii Moldova, fondatoare a unor firme de administrare a navelor”"},
    },
}


def claude_text(rec, st, cfg):
    """Textul în română (Claude, cu plafon lunar propriu). None = se folosește șablonul."""
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    spent = float(st.setdefault("cost", {}).get(month, 0.0))
    if spent >= float(cfg["buget_lunar_usd"]) or not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    data = {k: rec[k] for k in ("tip", "nume", "nume_lista", "alias", "nastere", "loc_nastere", "gen", "cetatenie",
                                "functii", "note", "inregistrare", "infiintare", "adresa", "baza_md")}
    data["sanctiuni"] = [{k: s.get(k) for k in ("jurisdictii", "autoritate", "program", "data", "motiv", "prevederi")}
                         for s in rec["sanctiuni"]]
    data["legaturi"] = [{k: l[k] for k in ("nume", "legatura", "rol")} for l in rec["legaturi"]]
    M.CLAUDE_USE.clear()
    out = M._claude_json(SYSTEM, json.dumps(data, ensure_ascii=False), SCHEMA, cfg["model"], max_tokens=4000, timeout=120)
    cost = sum(M.claude_cost(*u) for u in M.CLAUDE_USE)
    M.CLAUDE_USE.clear()
    st["cost"][month] = round(spent + cost, 4)
    if not out or not out.get("nume_ro", "").strip():
        return None
    return {k: (out.get(k) or "").strip() for k in SCHEMA["required"]}


def gender_word(rec):
    g = (rec.get("ro") or {}).get("gen") or {"female": "f", "male": "m"}.get(rec.get("gen"), "necunoscut")
    if rec["tip"] == "organizatie":
        return "firma din Republica Moldova", "sancționată"
    return {"f": ("cetățeana RM", "născută", "sancționată"), "m": ("cetățeanul RM", "născut", "sancționat")}.get(
        g, ("cetățeanul/cetățeana RM", "născut(ă)", "sancționat(ă)"))


def display_name(rec):
    return tidy((rec.get("ro") or {}).get("nume_ro") or rec["nume"])


def sanction_phrase(rec):
    """„SUA (OFAC) la 08.12.2026 (IRAN-EO13902) și Uniunea Europeană la 15.06.2026”."""
    parts, seen = [], set()
    for s in sorted(rec["sanctiuni"], key=lambda s: s.get("data") or "9999"):
        for j in s.get("jurisdictii") or []:
            if j in seen:
                continue
            seen.add(j)
            prog = f" ({E(s['program'])})" if s.get("program") and len(s["program"]) < 60 else ""
            parts.append(f"<b>{E(j)}</b>" + (f" la {fmt_date(s['data'])}" if s.get("data") else "") + prog)
    if not parts:
        parts = [f"<b>{E(j['nume'])}</b>" for j in rec["jurisdictii"]]
    return ", ".join(parts[:-1]) + (" și " if len(parts) > 1 else "") + parts[-1] if parts else "—"


def official_links(rec, limit=4):
    out, seen = [], set()
    for s in rec["sanctiuni"]:
        u = s.get("url")
        if u and u not in seen:
            seen.add(u)
            out.append((f"{(s.get('jurisdictii') or [''])[0] or s.get('autoritate') or 'Sursa oficială'} — actul/pagina listei", u))
    for j in rec["jurisdictii"]:
        if j["url"] and j["url"] not in seen:
            seen.add(j["url"])
            out.append((f"{j['nume']} — lista oficială", j["url"]))
    return out[:limit]


def proposal_text(rec, known):
    ro = rec.get("ro") or {}
    name = display_name(rec)
    if rec["tip"] == "organizatie":
        who = f"firma din Republica Moldova <b>{E(name)}</b>"
        extra = []
        if rec["inregistrare"]:
            extra.append("nr. de înregistrare " + E(", ".join(rec["inregistrare"][:2])))
        if rec["infiintare"]:
            extra.append("înființată la " + E(rec["infiintare"]))
        verb = "sancționată"
        head = "A fost identificată " + who + (f" ({'; '.join(extra)})" if extra else "")
    else:
        art, born, verb = gender_word(rec)
        other = [n for n in rec["nume_lista"] + rec["alias"] if name_key(n) != name_key(name)][:2]
        head = f"A fost identificat{'ă' if art.startswith('cetățeana') else ''} {art} <b>{E(name)}</b>"
        if other:
            head += f" ({E(', '.join(other))})"
        if rec["nastere"]:
            head += f", {born} la {E(rec['nastere'][0])}"
            if rec["loc_nastere"]:
                head += f" în {E(rec['loc_nastere'][0])}"
    txt = f"{head}, {verb} de {sanction_phrase(rec)}"
    why = ro.get("in_legatura_cu") or ""
    if not why:
        why = next((s["motiv"] for s in rec["sanctiuni"] if s.get("motiv")), "")
        why = f"motivarea oficială (în original): „{M.short_title(why, 220).rstrip('.')}”" if why else ""
    if why:
        txt += f", în legătură cu {E(why.rstrip('.'))}"
    txt += "."
    if rec["legaturi"]:
        bits = []
        for l in rec["legaturi"][:8]:
            k = find_known([l["nume"]], known)
            nm = f"<a href=\"{ADRESA}/persoane/{k[0]}/\">{E(k[2])}</a>" if k and k[0] else E(tidy(l["nume"]))
            tags = [l["legatura"]] + (["în registru"] if k and k[0] else (["sancționat(ă)"] if l["sanctionat"] else []))
            bits.append(f"{nm} ({E('; '.join(tags))})")
        fiz = [b for b, l in zip(bits, rec["legaturi"]) if l["tip"] == "persoana"]
        jur = [b for b, l in zip(bits, rec["legaturi"]) if l["tip"] != "persoana"]
        txt += "\nEste conectat" + ("ă" if verb.endswith("ă") else "") + " cu următoarele "
        txt += "; ".join(x for x in (("persoane fizice: " + ", ".join(fiz)) if fiz else "",
                                      ("persoane juridice: " + ", ".join(jur)) if jur else "") if x) + "."
    else:
        txt += "\nListele oficiale nu indică persoane sau firme conectate."
    basis = {"cetățenie": "cetățenia RM", "naționalitate": "naționalitatea RM", "înregistrare": "înregistrarea în RM",
             "țară": "țara RM", "adresă": "adresa din RM"}.get(rec["baza_md"], rec["baza_md"])
    links = " · ".join(f'<a href="{E(u)}">{E(t)}</a>' for t, u in official_links(rec))
    rubrica = "Organizații" if rec["tip"] == "organizatie" else "registrul principal (persoane sancționate)"
    return (f"🆕 <b>Propunere: fișă OSINT nouă</b>\n\n{txt}\n\n"
            f"🔎 Legătura cu RM: {E(basis)}, potrivit listei.\n"
            f"📎 Surse oficiale: {links or '—'}\n"
            f"Verificare încrucișată: <a href=\"{E(rec['opensanctions'])}\">OpenSanctions</a>\n\n"
            f"La „Aprob”, fișa intră pe site în {rubrica}, cu biografie, surse și monitorizare în știri.")


# ───────────────────────── căutarea zilnică ─────────────────────────

def new_token(st):
    st["n"] = max(int(st.get("n", TOKEN_START)), TOKEN_START) + 1
    return f"p{st['n']}"


def daily(cfg, st, admin, path=None):
    known = known_registry()
    tmp = None
    if not path:
        url, version = dataset_url(cfg)
        keep = os.environ.get("NOI_FTM_PASTREAZA")  # date_lipsa.py folosește aceeași descărcare
        tmp = keep or tempfile.NamedTemporaryFile(suffix=".ftm.json", delete=False).name
        download(url, tmp)
        path = tmp
        if keep:
            tmp = None
        st["versiune"] = version
    try:
        cand, sanc, rels, names = scan(path, set(cfg["seturi_excluse"]))
    finally:
        if tmp:
            os.remove(tmp)
    first_run = "vazute" not in st
    seen = set(st.setdefault("vazute", []))
    decided = set(st.setdefault("respinse", [])) | set(st.setdefault("aprobate", {}))
    pending = {p["id"] for p in st.setdefault("propuneri", {}).values() if p.get("stare") == "asteapta"}
    fresh, backlog, in_reg = [], [], 0
    for eid, e in cand.items():
        if eid in decided or eid in pending:
            continue
        nms = props(e, "name") + props(e, "alias") + [e.get("caption", "")]
        if find_known(nms, known):
            in_reg += 1
            continue
        rec = build_record(e, sanc, rels, names, md_basis(e))
        if not rec["sanctiuni"] and not rec["jurisdictii"]:
            continue
        (backlog if (first_run or eid in seen) else fresh).append(rec)
    st["vazute"] = sorted(set(cand) | seen)
    key = lambda r: (r["ultima_desemnare"] or r["vazut_prima_data"] or "")  # noqa: E731
    fresh.sort(key=key, reverse=True)
    backlog.sort(key=key, reverse=True)
    picked = fresh[:cfg["max_noi_zi"]] + backlog[:cfg["max_propuneri_zi"]]
    sent = 0
    for rec in picked:
        rec["ro"] = claude_text(rec, st, cfg)
        tok = new_token(st)
        text = proposal_text(rec, known)
        mid = admin.ask(text, [[("✅ Aprob", f"a:{tok}"), ("❌ Resping", f"r:{tok}")]]) if admin else 0
        if mid is None:
            continue
        st["propuneri"][tok] = {"id": rec["id"], "msg": mid, "text": text, "stare": "asteapta",
                                "trimis": M.local().isoformat(timespec="minutes"), "rec": rec}
        sent += 1
    left = len(fresh) + len(backlog) - sent
    st["ramase"] = left
    st["ultima_rulare"] = M.local().isoformat(timespec="minutes")
    note = (f"🔎 <b>Căutare zilnică în listele oficiale de sancțiuni</b> ({M.local().strftime('%d.%m.%Y %H:%M')})\n"
            f"Cetățeni/firme RM pe liste: {len(cand)}; deja în registru: {in_reg}; "
            f"propuse acum: {sent}" + (f" (dintre care noi pe liste: {min(len(fresh), sent)})" if fresh else "")
            + (f"; rămase pentru zilele următoare: {left} (câte {cfg['max_propuneri_zi']} pe zi)" if left > 0 else "")
            + ".")
    if admin and (sent or not st.get("nota_zi") == today().isoformat()):
        admin.send(note)
        st["nota_zi"] = today().isoformat()
    print(re.sub(r"<[^>]+>", "", note))
    return sent


# ───────────────────────── aprobare: fișa pe site ─────────────────────────

def slug(s):
    s = latin(s) if re.search(r"[а-яё]", (s or "").lower()) else M.norm(s)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40] or "fara-nume"


def next_person_n():
    ns = [c["n"] for c in load(os.path.join(CONT, "meta.json"), []) if isinstance(c.get("n"), int)]
    ns += [p["n"] for p in load(os.path.join(ROOT, "persons.json"), []) if isinstance(p.get("n"), int)]
    return max(ns or [0]) + 1


def next_org_n():
    ns = [int(c["n"][1:]) for c in load(os.path.join(CONT, "organizatii.json"), []) if re.fullmatch(r"O\d+", str(c.get("n")))]
    ns += [int(p["n"][1:]) for p in (load(os.path.join(ROOT, "data", "persoane_auto.json"), {}) or {}).get("persoane", [])
           if re.fullmatch(r"O\d+", str(p.get("n")))]
    return "O%02d" % (max(ns or [0]) + 1)


def _template_head():
    """Stilul fișelor existente (aceeași foaie de stil ca fișa 32), ca fișa nouă să arate la fel."""
    for f in ("32-alina-samson.html", "O18-zolos-shipping.html"):
        p = os.path.join(CONT, "fise", f)
        if os.path.exists(p):
            t = open(p, encoding="utf-8").read()
            i = t.find("<style")
            j = t.find("</head>")
            if i > 0 and j > i:
                return t[i:j]
    return "<style>body{font:15px/1.6 system-ui;margin:24px;max-width:1100px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:8px;text-align:left}</style>"


def src_link(t, u):
    return f'<a class="source-link" href="{E(u)}" rel="noopener noreferrer" target="_blank">{E(t)}</a>'


def fisa_sections(rec, rid, known):
    """[(titlu, html)] — conținutul fișei, din datele oficiale (aceleași secțiuni și în Word)."""
    ro = rec.get("ro") or {}
    name = display_name(rec)
    off = official_links(rec, limit=8)
    offh = " ".join(src_link(t, u) for t, u in off)
    src1 = src_link(off[0][0], off[0][1]) if off else src_link("OpenSanctions", rec["opensanctions"])
    org = rec["tip"] == "organizatie"
    rows = [("Nume conform listelor", "; ".join(rec["nume_lista"]) or rec["nume"])]
    if rec["alias"]:
        rows.append(("Alte forme ale numelui", ", ".join(rec["alias"])))
    if org:
        if rec["inregistrare"]:
            rows.append(("Număr de înregistrare / fiscal", ", ".join(rec["inregistrare"])))
        if rec["infiintare"]:
            rows.append(("Data înregistrării", rec["infiintare"]))
    else:
        if rec["nastere"]:
            rows.append(("Data nașterii", ", ".join(rec["nastere"])))
        if rec["loc_nastere"]:
            rows.append(("Locul nașterii", ", ".join(rec["loc_nastere"])))
        rows.append(("Cetățenie", "; ".join(["Republica Moldova"] + [TARI.get(c, c.upper()) for c in rec["cetatenie"] if c != "md"])))
        if rec["functii"]:
            rows.append(("Funcții indicate în liste", "; ".join(rec["functii"])))
        # numerele actelor de identitate NU intră în fișe (regulă pentru toate fișele, 11.12.2026)
    if rec["adresa"]:
        rows.append(("Adresa indicată în liste", "; ".join(rec["adresa"])))
    s1 = ("<table><thead><tr><th>Indicator</th><th>Date documentate</th><th>Sursă</th></tr></thead><tbody>"
          + "".join(f"<tr><td>{E(a)}</td><td>{E(b)}</td><td>{src1}</td></tr>" for a, b in rows) + "</tbody></table>"
          + f"<p><strong>Surse:</strong> {offh}</p>")
    srt = sorted(rec["sanctiuni"], key=lambda s: s.get("data") or "9999")
    s2 = ("<table><thead><tr><th>Data</th><th>Jurisdicția</th><th>Actul / programul</th><th>Surse</th></tr></thead><tbody>"
          + "".join(f"<tr><td>{E(fmt_date(s.get('data')) or 'nedatat în listă')}</td><td>{E(', '.join(s.get('jurisdictii') or []) or s.get('autoritate'))}</td>"
                    f"<td>{E(s.get('program') or s.get('autoritate') or '—')}</td><td>"
                    + " ".join(src_link(t, u) for t, u in ([("Actul / pagina oficială", s["url"])] if s.get("url") else [])
                               + ([("Lista oficială", s["oficial"])] if s.get("oficial") else [])) + "</td></tr>"
                    for s in _fara_dubluri(srt)) + "</tbody></table>")
    if not srt:
        s2 = "<ul>" + "".join(f"<li>{E(j['nume'])} — {src_link('lista oficială', j['url']) if j['url'] else ''}</li>"
                              for j in rec["jurisdictii"]) + "</ul>"
    mot = ro.get("motivare_ro") or ""
    orig = [s["motiv"] for s in srt if s.get("motiv")]
    s3 = ""
    if mot:
        s3 += "".join(f"<p>{E(x)}</p>" for x in mot.split("\n") if x.strip())
    elif orig:
        s3 += "<p>Motivarea din lista oficială (textul original):</p>" + "".join(f"<blockquote>{E(x)}</blockquote>" for x in orig[:3])
    else:
        s3 += "<p>Listele oficiale citite nu publică o motivare pentru această înregistrare.</p>"
    if mot and orig:
        s3 += "<details><summary>Textul original al motivării</summary>" + "".join(f"<p>{E(x)}</p>" for x in orig[:3]) + "</details>"
    s3 += (f"<p><strong>Surse primare:</strong> {offh}</p><div class=\"case\"><strong>Precizare:</strong> motivarea sancțiunilor "
           "aparține autorității care le-a adoptat; sancțiunile sunt măsuri administrative, nu hotărâri judecătorești. "
           "Doar o hotărâre judecătorească definitivă stabilește vinovăția unei persoane.</div>")
    if rec["legaturi"]:
        tr = []
        for l in rec["legaturi"]:
            k = find_known([l["nume"]], known)
            nm = f'<a class="portal-link" href="/fise/{E(k[0])}.html">{E(k[2])}</a>' if k and k[0] else E(tidy(l["nume"]))
            tr.append(f"<tr><td>{nm}</td><td>{'persoană fizică' if l['tip'] == 'persoana' else 'persoană juridică'}</td>"
                      f"<td>{E(l['legatura'])}{(' (' + E(l['rol']) + ')') if l['rol'] else ''}</td>"
                      f"<td>{'da' if l['sanctionat'] else 'nu (potrivit listelor citite)'}</td></tr>")
        s4 = ("<table><thead><tr><th>Nume</th><th>Tip</th><th>Legătura, potrivit listelor</th><th>Sancționat(ă)</th></tr></thead><tbody>"
              + "".join(tr) + f"</tbody></table><p><strong>Surse:</strong> {offh} {src_link('OpenSanctions — legăturile înregistrării', rec['opensanctions'])}</p>")
    else:
        s4 = "<p>Listele oficiale citite nu indică persoane sau firme conectate.</p>"
    first = fmt_date(rec["prima_desemnare"]) or "data indicată în liste"
    g = ro.get("gen") or {"female": "f", "male": "m"}.get(rec.get("gen"), "")
    cine = {"f": "este cetățeană a", "m": "este cetățean al"}.get(g, "are cetățenia")
    s5 = (f"<p>{E(name)} este în{'clusă' if org else ' registru'} pentru că "
          f"{'este o firmă înregistrată în Republica Moldova' if org else cine + ' Republicii Moldova, potrivit listelor oficiale,'} "
          f"și figurează pe listele de sancțiuni ale: {E(', '.join(j['nume'] for j in rec['jurisdictii']))} (prima desemnare: {E(first)}). "
          "Motivarea aparține autorităților care au adoptat sancțiunile; persoana beneficiază de prezumția de nevinovăție.</p>"
          f"<p class=\"note\">Fișă generată automat la {today().strftime('%d.%m.%Y')} din listele oficiale de sancțiuni, după aprobarea "
          "utilizatoarei. Investigațiile jurnalistice, dosarele penale și activitatea publică nu au fost încă documentate; "
          "știrile noi apar automat pe profil, din monitorizare.</p>")
    secs = [("Date de identificare", s1), ("Cronologia sancțiunilor internaționale", s2),
            ("Motivarea oficială a sancțiunilor", s3),
            ("Persoane și entități conectate" if not org else "Persoane și firme conectate", s4), ("Concluzie și limite", s5)]
    return secs, off


def fisa_html(rec, rid, n, known):
    ro = rec.get("ro") or {}
    name = display_name(rec)
    secs, off = fisa_sections(rec, rid, known)
    num = str(n)
    nav = "".join(f'<a href="#s{i}">{num}.{i}. {E(t)}</a>' for i, (t, _) in enumerate(secs, 1)) + '<a href="#sources">Indexul surselor ↗</a>'
    body = "".join(f'<section class="panel" id="s{i}"><h2>{num}.{i}. {E(t)}</h2>{h}</section>' for i, (t, h) in enumerate(secs, 1))
    allsrc = off + [("OpenSanctions — înregistrarea consolidată (verificare încrucișată)", rec["opensanctions"])]
    body += ('<section class="panel" id="sources"><h2>Indexul surselor</h2><ul>'
             + "".join(f"<li>{src_link(t, u)}</li>" for t, u in allsrc)
             + f"</ul><p class=\"note\">Fișă întocmită la {today().strftime('%d.%m.%Y')} din surse publice oficiale.</p></section>")
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    sanc = ", ".join(j["nume"] for j in rec["jurisdictii"])
    facts = [("Sancțiuni", f"{sanc}"), ("Prima desemnare", fmt_date(rec["prima_desemnare"]) or "—")]
    if rec["tip"] == "organizatie":
        facts.append(("Înregistrare", ", ".join(rec["inregistrare"][:1]) or "Republica Moldova"))
    else:
        facts.append(("Data nașterii", rec["nastere"][0] if rec["nastere"] else "—"))
    gen = ro.get("gen") or {"female": "f", "male": "m"}.get(rec.get("gen"), "")
    stat = ("Sancționată" if rec["tip"] == "organizatie" or gen == "f" else ("Sancționat" if gen == "m" else "Sancționat(ă)")) + f" de {sanc}"
    hero = (f'<header class="hero"><div class="hero-title">FIȘA OSINT NR. {E(num)} — {E(name.upper())}</div><div class="profile">'
            f'<div style="width:140px;height:140px;border-radius:12px;background:#dfe8f3;display:flex;align-items:center;justify-content:center;'
            f'font:700 36px system-ui;color:#5b6f86;flex:0 0 140px">{E(initials)}</div><div><h3>{E(name)}</h3>'
            f'<p>{E(ro.get("descriere") or ("Firmă din Republica Moldova" if rec["tip"] == "organizatie" else {"f": "Cetățeană a Republicii Moldova", "m": "Cetățean al Republicii Moldova"}.get(gen, "Cetățenia Republicii Moldova")))}</p>'
            f'<p class="status">{E(stat)}</p><p>Data de referință: {today().strftime("%d.%m.%Y")}</p></div></div><div class="facts">'
            + "".join(f'<div class="fact"><small>{E(a)}</small><strong>{E(b)}</strong></div>' for a, b in facts) + "</div></header>")
    back = '<a class="ssot-link" href="/organizatii/">← Organizații</a>' if rec["tip"] == "organizatie" else '<a class="ssot-link" href="/">← Persoane sancționate</a>'
    return ('<!DOCTYPE html>\n\n<html lang="ro"><head><meta charset="utf-8"/><meta content="width=device-width,initial-scale=1" name="viewport"/>'
            f"<title>Fișa OSINT {E(num)} — {E(name)}</title>{_template_head()}</head><body><header class=\"top\"><div class=\"brand\">"
            f"REGISTRU DOCUMENTAR / OSINT<small>Republica Moldova · {today().strftime('%d.%m.%Y')} · Fișa {E(num)}</small></div>"
            '<button onclick="window.print()">Imprimă / PDF</button></header><div class="layout"><aside class="sidebar"><h2>Cuprinsul fișei</h2>'
            f'<nav>{nav}</nav></aside><main><div class="ssot-toolbar">{back}<a class="ssot-link" href="/registru/surse.html">Indexul surselor</a></div>'
            f"{hero}{body}</main></div></body></html>")


# Autoritățile din listele OpenSanctions vin în engleză/franceză/japoneză; pe site totul e în română (18.12.2026).
AUT_RO = {
    "national security and defense council": "",  # = CNSA, deja în „Ucraina (CNSA)”
    "global affairs canada": "Ministerul Afacerilor Externe al Canadei",
    "directorate‑general for financial stability, financial services and capital markets union": "Comisia Europeană (DG FISMA)",
    "directorate-general for financial stability, financial services and capital markets union": "Comisia Europeană (DG FISMA)",
    "council of the european union": "Consiliul Uniunii Europene",
    "state secretariat for economic affairs": "",  # = SECO, deja în „Elveția (SECO)”
    "財務省": "Ministerul Finanțelor al Japoniei",
    "uk": "", "principauté de monaco": "",
    "ministry of foreign affairs and trade": "Ministerul Afacerilor Externe și Comerțului",
    "department of foreign affairs and trade": "Departamentul Afacerilor Externe și Comerțului",
    "federal public service finance": "Serviciul Public Federal Finanțe",
    "direction générale du trésor": "Direcția Generală a Trezoreriei",
    "office of foreign assets control": "",
}


def aut_ro(aut):
    a = (aut or "").strip()
    return AUT_RO.get(a.lower(), a)


def text_ro(t):
    """Curăță fragmentele în franceză din actele copiate în liste: „du 13/09/2023” → „din 13.09.2023”."""
    t = re.sub(r"\bdu (\d{2})/(\d{2})/(\d{4})", r"din \1.\2.\3", t or "")
    for a, b in (("intégrité territoriale", "integritate teritorială"), ("Moldavie", "Moldova"), ("  ", " ")):
        t = t.replace(a, b)
    return t


def program_ro(p):
    """Programul se arată doar când e scurt și în alfabet latin (fără texte lungi în engleză sau japoneză)."""
    p = text_ro((p or "").strip())
    m = re.match(r"(\(UE\) \d{4}/\d+ din \d{2}\.\d{2}\.\d{4})", p)  # Franța: „(UE) 2023/1765 du 13/09/2023 (…)”
    if m:
        return "Regulamentul " + m.group(1)
    if not p or len(p) > 60 or re.search(r"[\u3000-\u9fff]", p) or p.lower().startswith("ordinance"):
        return ""
    return p


def _fara_dubluri(srt):
    """Același act, aceeași zi, aceeași jurisdicție = un singur rând în tabel (ex. 133/2017 de trei ori la fișa 48)."""
    vaz, out = set(), []
    for s in srt:
        k = (s.get("data"), tuple(s.get("jurisdictii") or []), s.get("program") or s.get("autoritate"))
        if k not in vaz:
            vaz.add(k)
            out.append(s)
    return out


def bio_events(rec):
    """Biografia cronologică: desemnările (din liste) + înființarea firmei; fiecare cu sursa oficială.
    18.12.2026: pentru Ucraina, doar primul act e „Sancționat”; actele ulterioare din registrul CNSA pot fi prelungiri,
    modificări sau excluderi (ex. Decretul 224/2016 a scos 29 de jurnaliști), deci sunt descrise neutru. Data de sfârșit se afișează."""
    ev = []
    if rec["tip"] == "organizatie" and rec["infiintare"]:
        ev.append({"data": rec["infiintare"], "text": "Firma este înregistrată în Republica Moldova, potrivit listelor de sancțiuni.",
                   "acuzare": False, "surse": [{"titlu": t, "url": u} for t, u in official_links(rec, 1)]})
    gen = (rec.get("ro") or {}).get("gen")
    word = "Sancționată" if rec["tip"] == "organizatie" or gen == "f" else ("Sancționat" if gen == "m" else "Sancționat(ă)")
    vazut = set()
    for s in sorted(rec["sanctiuni"], key=lambda s: s.get("data") or "9999"):
        j = ", ".join(s.get("jurisdictii") or []) or s.get("autoritate") or "autoritate"
        surse = ([{"titlu": f"{j} — actul/pagina oficială", "url": s["url"]}] if s.get("url") else []) + \
                ([{"titlu": f"{j} — lista oficială", "url": s["oficial"]}] if s.get("oficial") else [])
        prog, aut = program_ro(s.get("program")), aut_ro(s.get("autoritate"))
        ua = "Ucrain" in j
        if ua and j in vazut:
            txt = (f"Act ulterior în registrul de sancțiuni al Ucrainei (CNSA): Decretul {prog}" if prog else
                   "Act ulterior în registrul de sancțiuni al Ucrainei (CNSA)") + \
                  " (poate fi prelungire, modificare sau excludere; conținutul se verifică în decret)"
        else:
            txt = f"{word} de {j}" + (f" ({prog})" if prog else "") + \
                  (f"; autoritatea: {aut}" if aut and aut not in j else "")
        vazut.add(j)
        if s.get("sfarsit"):
            txt += f"; măsură încheiată la {fmt_date(s['sfarsit']) or s['sfarsit']}"
        ev.append({"data": fmt_date(s.get("data")) or "nedatat", "text": text_ro(txt) + ".",
                   "acuzare": False, "surse": surse or [{"titlu": "OpenSanctions — înregistrarea", "url": rec["opensanctions"]}]})
    seen, out = {}, []
    for e in ev:  # aceeași jurisdicție, aceeași zi (ex. UE din două seturi: UKR și EU-UKR) = un singur eveniment, sursele unite
        k = (e["data"], e["text"].split(" (")[0].split(";")[0])
        if k in seen:
            for s in e["surse"]:
                if s["url"] not in [x["url"] for x in seen[k]["surse"]]:
                    seen[k]["surse"].append(s)
            continue
        seen[k] = e
        out.append(e)
    return out


def variants(rec):
    out = []
    for n in [display_name(rec)] + rec["nume_lista"] + rec["alias"]:
        n = (n or "").strip()
        if not n or len(n) > 60 or "," in n:
            if "," in n and len(n.split(",")) == 2:  # „SAMSON, Alina” → „Alina Samson”
                a, b = [x.strip() for x in n.split(",")]
                n = f"{b} {a.title() if a.isupper() else a}"
            else:
                continue
        if n.isupper():
            n = n.title()
        if name_key(n) and n not in out:
            out.append(n)
    return out[:8]


def plain(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def apply_approval(tok, choice, who, st):
    """Aplică o apăsare: „a” = fișa intră pe site; „r” = nu mai e propusă. Doar fișiere (fără Telegram)."""
    p = st.get("propuneri", {}).get(tok)
    if not p or p["stare"] != "asteapta":
        print("Nimic de aplicat (propunere necunoscută sau deja decisă).")
        return None
    rec = p["rec"]
    p.update({"stare": choice, "decis": M.local().isoformat(timespec="minutes"), "de": who})
    if choice == "r":
        if rec["id"] not in st.setdefault("respinse", []):
            st["respinse"].append(rec["id"])
        return {"stare": "r"}
    known = known_registry()
    k = find_known([display_name(rec)] + rec["nume_lista"] + rec["alias"], known)
    if k and k[0]:  # între timp a intrat în registru (de ex. adăugat manual)
        st.setdefault("aprobate", {})[rec["id"]] = k[0]
        p["rezultat"] = k[0]
        return {"stare": "a", "id": k[0], "existent": True}
    name = display_name(rec)
    ro = rec.get("ro") or {}
    day = today().isoformat()
    org = rec["tip"] == "organizatie"
    n = next_org_n() if org else next_person_n()
    rid = f"{n}-{slug(name)}" if org else f"{n:02d}-{slug(name)}"
    page = fisa_html(rec, rid, n, known)
    os.makedirs(os.path.join(CONT, "fise"), exist_ok=True)
    with open(os.path.join(CONT, "fise", rid + ".html"), "w", encoding="utf-8") as f:
        f.write(page)
    sanc = ", ".join(j["nume"] for j in rec["jurisdictii"])
    rezumat = ro.get("rezumat") or (f"{'Firmă din Republica Moldova' if org else 'Cetățean(ă) al(a) Republicii Moldova'}, "
                                    f"sancționat{'ă' if org else '(ă)'} de {sanc} (prima desemnare: {fmt_date(rec['prima_desemnare']) or '—'}).")
    categorie = ro.get("categorie") or f"Desemnare {sanc}"
    linked = []
    for l in rec["legaturi"]:
        kk = find_known([l["nume"]], known)
        if kk and kk[0] and kk[0] not in linked:
            linked.append(kk[0])
    for other, rid2 in st.get("aprobate", {}).items():  # legăturile cu fișele create anterior prin această căutare
        if any(l["id"] == other for l in rec["legaturi"]) and rid2 not in linked:
            linked.append(rid2)
    bio = bio_events(rec)
    vs = variants(rec)
    official = [u for _, u in official_links(rec, 8)]
    if org:
        orgs = load(os.path.join(CONT, "organizatii.json"), [])
        orgs.append({
            "n": n, "id": rid, "nume": name, "organizatie": True, "insigne": [],
            "regimuri": list(dict.fromkeys(j["nume"].split(" (")[0].replace("Uniunea Europeană", "UE") for j in rec["jurisdictii"])),
            "adaugat": day, "revizuire": (today() + dt.timedelta(days=182)).isoformat(),
            "categorie": categorie, "statut": f"Organizație sancționată ({sanc})", "rezumat": rezumat,
            "motiv_monitorizare": (f"Firmă din Republica Moldova sancționată de {sanc}, propusă de căutarea zilnică în listele oficiale "
                                   f"și aprobată de utilizatoare la {today().strftime('%d.%m.%Y')}. Afirmațiile sunt redate ca motivări ale autorităților."),
            "legat_de": linked,
            "date_identificare": [[a, b] for a, b in (("Denumire", "; ".join(rec["nume_lista"]) or name),
                                                    ("Înregistrare", ", ".join(rec["inregistrare"]) + (f", {rec['infiintare']}" if rec["infiintare"] else "")),
                                                    ("Adresa (liste)", "; ".join(rec["adresa"])),
                                                    ("Sancțiuni", "; ".join(f"{', '.join(s.get('jurisdictii') or [])} {s.get('program') or ''} ({fmt_date(s.get('data'))})".strip()
                                                                            for s in rec["sanctiuni"][:6]))) if b.strip(" ,")],
            "biografie": bio, "auto_noi_sanctionati": rec["id"],
        })
        save(os.path.join(CONT, "organizatii.json"), orgs)
    else:
        meta = load(os.path.join(CONT, "meta.json"), [])
        meta.append({"n": n, "id": rid, "nume": name, "categorie": categorie, "rezumat": rezumat,
                     "linkuri": page.count("href="), "sectiuni": page.count('class="panel"'), "imagini": 0})
        save(os.path.join(CONT, "meta.json"), meta)
        bios = load(os.path.join(CONT, "biografii.json"), {})
        bios[rid] = bio
        save(os.path.join(CONT, "biografii.json"), bios)
        save(os.path.join(ROOT, "data", "persons", rid + ".json"), {
            "n": n, "id": rid, "name": name, "variants": vs, "category": categorie, "summary": rezumat,
            "birth_date": rec["nastere"][0] if rec["nastere"] else "", "citizenship": "Republica Moldova",
            "stats": {"links": 0, "sections": 0, "images": 0}, "sources": official,
            "registry_edition": today().strftime("%d.%m.%Y")}, indent=2)
        pers = load(os.path.join(ROOT, "persons.json"), [])
        pers.append({"n": n, "id": rid, "name": name, "variants": vs, "context_required": [], "surnames": [],
                     "context_moldova": True})
        save(os.path.join(ROOT, "persons.json"), pers, indent=2)
    if org:  # firmele se urmăresc în știri ca organizațiile O18–O20 (persoane_auto.json)
        ap = os.path.join(ROOT, "data", "persoane_auto.json")
        auto = load(ap, {}) or {}
        auto.setdefault("persoane", []).append({
            "name": name, "variants": vs, "context_required": ["srl", "sanct", "санкц", "moldov", "молдов", "chisin", "кишин", "ofac"],
            "propus": day, "linked_to": [x for x in linked], "motiv": [f"Aprobat de utilizatoare la {today().strftime('%d.%m.%Y')}: firmă sancționată ({sanc}), "
                                                                       "propusă de căutarea zilnică în listele oficiale."],
            "articole": [], "n": n, "id": rid, "organizatie": True, "auto": False, "since": day, "aprobat": True})
        save(ap, auto)
    caut = load(os.path.join(CONT, "cautare.json"), {})
    caut[rid] = plain(page)[:20000]
    save(os.path.join(CONT, "cautare.json"), caut)
    surse = load(os.path.join(CONT, "surse.json"), [])
    for u in official + [rec["opensanctions"]]:
        e = next((x for x in surse if x.get("url") == u), None)
        if e is None:
            surse.append({"url": u, "fise": [rid]})
        elif rid not in e.setdefault("fise", []):
            e["fise"].append(rid)
    save(os.path.join(CONT, "surse.json"), surse)
    st.setdefault("aprobate", {})[rec["id"]] = rid
    p["rezultat"] = rid
    p["word"] = make_word(rec, rid, n, known)
    return {"stare": "a", "id": rid}


def make_word(rec, rid, n, known):
    """Fișa Word (aceleași secțiuni). Întoarce calea relativă sau "" dacă python-docx lipsește."""
    try:
        from docx import Document
        from docx.shared import Pt
    except ImportError:
        return ""
    name = display_name(rec)
    secs, off = fisa_sections(rec, rid, known)
    d = Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10.5)
    d.add_heading(f"Fișa OSINT nr. {n} — {name}", 0)
    d.add_paragraph(f"Registru documentar / OSINT · Republica Moldova · {today().strftime('%d.%m.%Y')}")
    if (rec.get("ro") or {}).get("rezumat"):
        d.add_paragraph(rec["ro"]["rezumat"])
    for i, (t, h) in enumerate(secs, 1):
        d.add_heading(f"{n}.{i}. {t}", 1)
        for tbl in re.findall(r"<table>.*?</table>", h, re.S):
            rows = [[plain(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)]
                    for r in re.findall(r"<tr>(.*?)</tr>", tbl, re.S)]
            rows = [r for r in rows if r]
            if rows:
                w = max(len(r) for r in rows)
                tb = d.add_table(rows=len(rows), cols=w)
                tb.style = "Table Grid"
                for ri, r in enumerate(rows):
                    for ci, c in enumerate(r):
                        tb.cell(ri, ci).text = c
        rest = re.sub(r"<table>.*?</table>", "", h, flags=re.S)
        for para in re.findall(r"<(?:p|blockquote|li|div)[^>]*>(.*?)</(?:p|blockquote|li|div)>", rest, re.S):
            if plain(para):
                d.add_paragraph(plain(para))
    d.add_heading("Indexul surselor", 1)
    for t, u in off + [("OpenSanctions — înregistrarea consolidată", rec["opensanctions"])]:
        d.add_paragraph(f"{t}: {u}", style="List Number")
    os.makedirs(WORD_DIR, exist_ok=True)
    fn = f"Fisa_OSINT_{n if isinstance(n, str) else '%02d' % n}_{slug(name).replace('-', '_').title()}.docx"
    d.save(os.path.join(WORD_DIR, fn))
    return os.path.relpath(os.path.join(WORD_DIR, fn), ROOT)


def send_document(admin, path, caption):
    if admin is None or admin.dry:
        print(f"[document] {path}: {caption}")
        return True
    data = open(path, "rb").read()
    boundary = "----noi" + hashlib.sha256(data[:4096]).hexdigest()[:24]
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in (("chat_id", str(admin.chat_id)), ("caption", caption), ("parse_mode", "HTML"))]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{os.path.basename(path)}"\r\n'
                 "Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document\r\n\r\n".encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    try:
        req = urllib.request.Request(f"https://api.telegram.org/bot{admin.token}/sendDocument", data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return bool(json.load(r).get("ok"))
    except Exception as e:  # noqa: BLE001
        print(f"Telegram sendDocument: {e}", file=sys.stderr)
        return False


def announce(tok, st, admin):
    """După salvarea pe GitHub: propunerea primește decizia (fără butoane) și, la aprobare, linkul fișei + Word."""
    p = st.get("propuneri", {}).get(tok)
    if not p or p["stare"] == "asteapta" or p.get("anuntat"):
        return
    stamp = M.local().strftime("%d.%m.%Y %H:%M")
    who = f" ({E(p.get('de'))})" if p.get("de") else ""
    if p["stare"] == "r":
        verdict = f"❌ <b>Respinsă</b>: nu va mai fi propusă · {stamp}{who}"
    else:
        rid = p.get("rezultat", "")
        verdict = (f"✅ <b>Aprobată</b> · {stamp}{who}\nFișa: <a href=\"{ADRESA}/persoane/{E(rid)}/\">{E(rid)}</a> "
                   "(apare pe site după reconstruire, în câteva minute). Intră în monitorizarea știrilor de la următoarea rulare.")
    base = p["text"].split("\n\nLa „Aprob”")[0]
    if admin:
        admin.edit(p["msg"], base + "\n\n" + verdict)
        if p["stare"] == "a" and p.get("word") and os.path.exists(os.path.join(ROOT, p["word"])):
            send_document(admin, os.path.join(ROOT, p["word"]), f"📄 Fișa Word: <b>{E(display_name(p['rec']))}</b>")
    p["anuntat"] = True


def settings(cfg):
    out = dict(DEFAULTS)
    out.update(cfg.get("noi_sanctionati") or {})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--sursa", help="fișier FollowTheMoney local (în loc de descărcare)")
    ap.add_argument("--aplica", nargs="+", metavar="ARG", help="PROPUNERE ALEGERE [CINE]")
    ap.add_argument("--anunta", metavar="PROPUNERE")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = load(a.config, {})
    M.TZ = M.ZoneInfo(cfg.get("timezone", "Europe/Chisinau"))
    s = settings(cfg)
    st = load(STATE, {}) or {}
    admin_id = M.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
    outbox = os.environ.get("MONITOR_OUTBOX") or os.path.join(HERE, "outbox")
    admin = M.Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), admin_id, a.dry_run, outbox) if admin_id else None
    if a.aplica:
        tok, choice = a.aplica[0], a.aplica[1] if len(a.aplica) > 1 else ""
        if not (re.fullmatch(r"p9\d{5}", tok) and choice in ("a", "r")):
            sys.exit(f"Apăsare necunoscută: {tok} {choice}")
        res = apply_approval(tok, choice, (a.aplica[2] if len(a.aplica) > 2 else "")[:60], st)
        save(STATE, st)
        print("Aplicat:", res)
        return
    if a.anunta:
        announce(a.anunta, st, admin)
        save(STATE, st)
        return
    if admin is not None and not admin.dry:
        M.detect_instant(admin)
    daily(s, st, admin, a.sursa)
    save(STATE, st)


if __name__ == "__main__":
    main()
