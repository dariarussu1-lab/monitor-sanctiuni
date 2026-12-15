"""Calculează conexiunile dintre persoanele din registru și entitățile din site/entitati.json.

O conexiune înseamnă că fișa persoanei menționează entitatea (sau o altă persoană
din registru). Pentru fiecare conexiune se păstrează de câte ori apare și 1–2 fraze
din fișă, ca dovadă. Folosit de build.py; doar biblioteca standard.
"""
import html
import json
import os
import re

SITE = os.path.dirname(os.path.abspath(__file__))


def fisa_text(path):
    with open(path, encoding="utf-8") as fh:
        doc = fh.read()
    doc = re.sub(r"<(style|script|nav|button)\b.*?</\1>", " ", doc, flags=re.S | re.I)
    # titlul unui eveniment („21.04.2026 — Actualizarea sancțiunilor”) despărțit de textul lui prin două puncte
    doc = re.sub(r"</strong>(\s*<p\b)", r":</strong>\1", doc, flags=re.I)
    # celulele unui rând de tabel rămân pe aceeași linie („Telesistem TV SRL | Activitate de administrare”)
    doc = re.sub(r"</t[dh]>\s*(?=<t[dh]\b)", " | ", doc, flags=re.I)
    doc = re.sub(r"<(br|/p|/li|/tr|/h[1-6]|/div|/td|/th|/figcaption|/dd|/dt)\b[^>]*>", "\n", doc, flags=re.I)
    doc = html.unescape(re.sub(r"<[^>]+>", " ", doc))
    return [re.sub(r"\s+", " ", l).strip() for l in doc.split("\n") if l.strip()]


# fraze despre registru în sine (numerotare, comasări), nu despre persoane
EDITORIAL = re.compile(r"fișel|fișa (?:nr\. )?\d|poziția \d|comasat|Fișa OSINT|Completări din registrul", re.I)


def sentences(lines):
    out = []
    for line in lines:
        for s in re.split(r"(?<=[.;!?])\s+(?=[A-ZĂÂÎȘȚ„(0-9])", line):
            s = s.strip()
            if len(s) > 15 and not EDITORIAL.search(s):
                out.append(s)
    return out


def person_patterns(persons):
    """Modele de căutare pentru fiecare persoană din registru (nume complet + nume de familie distinct)."""
    surnames = {}
    for p in persons:
        for s in p.get("surnames", []) or [p["name"].split()[-1]]:
            surnames.setdefault(s, []).append(p["id"])
    pats = {}
    for p in persons:
        alts = [re.escape(v) for v in p.get("variants", [p["name"]])]
        alts += [re.escape(v.upper()) for v in p.get("variants", [p["name"]]) if " " in v]
        last = p["name"].split()
        alts.append(re.escape(last[0]) + r"\s+" + re.escape(last[-1].upper()))
        for s in p.get("surnames", []) or [last[-1]]:
            if len(surnames.get(s, [])) == 1 and len(s) > 3:
                core = re.escape(s)
                if s == "Șor":  # nu „Partidul Șor”, „Miron Șor”, „rețeaua Șor”
                    alts.append(r"(?<!Miron )(?<!„)(?<!Partidul )(?<!Partidului )\bȘor\b(?!”)")
                    alts.append(r"\bȘOR\b")
                else:
                    alts.append(r"\b" + core + r"\b")
                    alts.append(r"\b" + re.escape(s.upper()) + r"\b")
        pats[p["id"]] = re.compile("|".join(alts))
    return pats


# Legătură DIRECTĂ = fișa descrie o relație (asociere, rol, finanțare, sancționare, cetățenie...).
# Legătură INDIRECTĂ = entitatea e doar menționată în fișă, fără o relație descrisă cu persoana.
RELATIE = re.compile(
    r"asocia|colabor|coordon|finanț|sprijin|susțin|membr|fondat|președint|lider|conduc|director|"
    r"administr|angaj|consilier|apropiat|controla|deține|deținut|proprietar|partener|împreună cu|"
    r"în numele|la indicația|afilia|candida|\bales\b|funcți|acționar|beneficiar|implica|organiz|"
    r"desemn|sancțion|inclus|interdicți|cetățen|născut|reședinț|stabilit|fugit|operat|transfer|"
    r"recrut|lucrat|prezentator|redactor|deputat|angajat|trezorier|contabil|mandat|întâlni|vizit|"
    r"deplasa|instruit|propus|numit|delegat|reprezent|patron|trust|asociere|legătur|rețea|sancțiun|"
    r"bașcan|interviu|emisiun|refugi|extrăd|condamn|acuzat", re.I)


# ROLURI: ce face persoana în raport cu entitatea, citit din fraza (sau rândul de tabel) care o menționează.
# Fiecare regulă: (model, eticheta — None = cuvântul găsit în fișă, fel). Ordinea = prioritatea.
# fel: "conducere" (administrare, fondare, proprietate, conducere), "editorial" (redacție, prezentare),
#      "membru", "sanctiune", "tara", "relatie".
ROLURI = [
    (r"redactor[- ]?(?:ș|s)ef\w*", "redactor-șef", "editorial"),
    (r"prezentat(?:or|oare)\w*", None, "editorial"),
    (r"moderat(?:or|oare)\w*", None, "editorial"),
    (r"jurnalist(?:ă|ul|a|e)?\b|corespondent\w*", None, "editorial"),
    (r"cofondat(?:or|oare)\w*|fondat(?:or|oare)\w*", None, "conducere"),
    (r"proprietar\w*", None, "conducere"),
    (r"acționar\w*", None, "conducere"),
    (r"beneficiar\w* (?:efectiv|final)\w*", None, "conducere"),
    (r"administrat(?:or|oare|orul|oarea)\b", None, "conducere"),
    (r"\badministr(?:are|area|ează|a|at|ată)\b", "administrare", "conducere"),
    (r"vicepreședint(?:e|ele|ă|a)\b", None, "conducere"),
    (r"președint(?:e|ele|ă|a)\b", None, "conducere"),
    (r"bașcan(?:ă|a|ul)?\b", None, "conducere"),
    (r"director(?:ul|oare|oarea)?\b(?: general)?", None, "conducere"),
    (r"lider\w*|conduc(?:e|ere|ător|ătoare|ătorul|ea|ând)\b\w*", "conducere", "conducere"),
    (r"trezorier\w*|contabil(?:ă|a|ul)?\b", None, "membru"),
    (r"deputat\w*", None, "membru"),
    (r"consilier\w*", None, "membru"),
    (r"candida\w+", "candidatură", "membru"),
    (r"membr[uăie]\w*", None, "membru"),
    (r"angaj\w+|activitat\w+ (?:la|în cadrul)", "activitate profesională", "membru"),
    (r"implementa\w+|implica\w+|organiz\w+|apartenen\w+", "implicare", "relatie"),
    (r"delapid\w+|fraud\w+|spălar\w+", "dosar de fraudă", "relatie"),
    (r"finanț\w+", "finanțare", "relatie"),
    (r"coordon\w+", "coordonare", "relatie"),
    (r"la indicația|în numele", "la indicația", "relatie"),
    (r"apropiat\w*", "apropiat", "relatie"),
    (r"colabor\w+", "colaborare", "relatie"),
    (r"asocia\w+|asocier\w*", "asociere", "relatie"),
    (r"sprijin\w*|susțin\w+", "sprijin", "relatie"),
    (r"întâlni\w+|vizit\w+|deplasa\w+", "vizite", "relatie"),
    (r"interviu\w*|emisiun\w+", "apariții media", "relatie"),
]
ROLURI_TARA = [
    (r"cetățen\w+|pașaport\w*", "cetățenie", "tara"),
    (r"născut\w*|naștere", "loc de naștere", "tara"),
    (r"refugi\w+|fugit\w*|ascun\w+|se află în|aflat în", "refugiu", "tara"),
    (r"extrăd\w+", "extrădare", "tara"),
    (r"reședinț\w+|stabilit\w*|domicil\w+|locuie\w+", "reședință", "tara"),
    (r"sancțion\w+|desemn\w+|măsuri restrictive|interdicți\w+", "sancțiuni", "sanctiune"),
    (r"finanț\w+", "finanțare", "relatie"),
    (r"întâlni\w+|vizit\w+|deplasa\w+|instruit\w*|instruire", "vizite", "relatie"),
    (r"colabor\w+|coordon\w+|în interesul|în numele", "colaborare", "relatie"),
]
ROLURI_SANCT = [
    (r"sancțiun\w*|regim\w*|sancțion\w+|desemn\w+|măsuri restrictive|inclus\w*|interdicți\w+|înghețar\w+|list\w+", "sancțiuni", "sanctiune"),
]
# între două persoane: doar tipul relației, nu funcțiile (acelea țin de organizații)
ROLURI_PERS = [r for r in ROLURI if r[2] == "relatie"] + [(r"împreună cu|alături de", "acțiuni comune", "relatie")]
REGIUNI = ("gagauzia", "transnistria")  # funcții publice într-o regiune: bașcan, consilier...
_R = {k: [(re.compile(m, re.I), e, f) for m, e, f in v] for k, v in
      {"general": ROLURI, "tara": ROLURI_TARA, "regiune": ROLURI_TARA + ROLURI, "sanctiuni": ROLURI_SANCT,
       "persoana": ROLURI_PERS}.items()}
IMPLICIT = {"sanctiuni": "sancțiuni"}


def norm(w):
    """Forma de dicționar a rolului, păstrând genul din fișă: președintele→președinte, fondatoarea→fondatoare."""
    w = w.lower().strip()
    if re.fullmatch(r"membr\w*", w):
        return "membră" if w.startswith("membră") else "membru"
    for suf, rep in (("ele", "e"), ("ul", ""), ("ea", "e"), ("ei", "ă"), ("a", "ă")):
        if w.endswith(suf) and len(w) > 6:
            return w[: -len(suf)] + rep
    return w


def role(sents, rx, tip):
    """Rolul cel mai specific găsit lângă mențiunea entității: (eticheta, fel) sau ("", "")."""
    rules = _R[tip if tip in _R else "general"]
    best = None
    for s in sents:
        for m in rx.finditer(s):
            a = s.rfind(";", 0, m.start()) + 1  # doar propoziția (clauza) cu mențiunea
            b = s.find(";", m.end())
            b = len(s) if b < 0 else b
            lo, hi = max(a, m.start() - 90), min(b, m.end() + 70)
            near = None  # rolul cel mai apropiat de mențiune („trezorieră a Partidului Șor”)
            for i, (r, et, fel) in enumerate(rules):
                for g in r.finditer(s, lo, hi):
                    if g.end() <= m.start():
                        dist = m.start() - g.end()
                    elif g.start() >= m.end():
                        dist = (g.start() - m.end()) * 2  # în română rolul stă de obicei înaintea entității
                    else:
                        continue
                    if near is None or (dist, i) < near[:2]:
                        near = (dist, i, et or norm(g.group(0)), fel)
            if near and (best is None or near[1] < best[0]):
                best = near[1:]
    return (best[1], best[2]) if best else ("", "")


def is_direct(sents, rx):
    return any(RELATIE.search(s) for s in sents if rx.search(s))


def evidence(sents, rx, limit=2):
    found = []
    ordered = [s for s in sents if RELATIE.search(s)] + [s for s in sents if not RELATIE.search(s)]
    for s in ordered:
        if rx.search(s):
            s = s if len(s) <= 320 else s[:317].rsplit(" ", 1)[0] + "…"
            if s not in found:
                found.append(s)
            if len(found) >= limit:
                break
    return found


def build(catalog, persons_by_id, fise_dir, portrete):
    cfg = json.load(open(os.path.join(SITE, "entitati.json"), encoding="utf-8"))
    ents = [e for e in cfg["entitati"] if e.get("id")]
    ent_rx = {e["id"]: re.compile(e["model"]) for e in ents}
    order = sorted(catalog, key=lambda c: c["n"])
    plist = [persons_by_id.get(c["id"], {"id": c["id"], "name": c["nume"]}) for c in order]
    prx = person_patterns(plist)

    nodes, links = [], []
    for i, c in enumerate(order, 1):
        nodes.append({"id": c["id"], "nume": c["nume"], "tip": "sanctionat", "nr": i,
                      "info": c["rezumat"], "img": ("/portrete/" + c["portret"]) if portrete and c.get("portret") else ""})
    for e in ents:
        img = ""
        for ext in ("png", "jpg", "jpeg", "webp"):  # imagine proprie pusă de utilizator
            if os.path.exists(os.path.join(SITE, "imagini_entitati", "%s.%s" % (e["id"], ext))):
                img = "/entitati/%s.%s" % (e["id"], ext)
                break
        if not img and os.path.exists(os.path.join(SITE, "continut", "entitati", e["id"] + ".png")):
            img = "/entitati/%s.png" % e["id"]
        nodes.append({"id": e["id"], "nume": e["nume"], "tip": e["tip"], "img": img})

    seen_pp = {}
    evenimente = []
    for c in order:
        path = os.path.join(fise_dir, c["id"] + ".html")
        if not os.path.exists(path):
            continue
        sents = sentences(fisa_text(path))
        text = "\n".join(sents)
        evenimente.extend(events(c["id"], sents, ent_rx, {o["id"]: prx[o["id"]] for o in order if o["id"] != c["id"]}))
        for e in ents:
            n = len(ent_rx[e["id"]].findall(text))
            if n:
                tip = "regiune" if e["id"] in REGIUNI else e["tip"]
                r, fel = role(sents, ent_rx[e["id"]], tip)
                d = 1 if (fel or is_direct(sents, ent_rx[e["id"]])) else 0
                r = (r or IMPLICIT.get(tip, "legătură")) if d else "mențiune"
                links.append({"s": c["id"], "t": e["id"], "n": n, "d": d, "r": r, "f": fel,
                              "ev": evidence(sents, ent_rx[e["id"]])})
        for other in order:
            if other["id"] == c["id"]:
                continue
            n = len(prx[other["id"]].findall(text))
            if not n:
                continue
            key = tuple(sorted((c["id"], other["id"])))
            ev = [("Din fișa %s: " % c["nume"]) + s for s in evidence(sents, prx[other["id"]], 1)]
            r, fel = role(sents, prx[other["id"]], "persoana")
            direct = 1 if (fel or is_direct(sents, prx[other["id"]])) else 0
            r = r or "legătură"
            if key in seen_pp:
                l = seen_pp[key]
                l["n"] += n
                if direct and (not l["d"] or (fel == "conducere" and l["f"] != "conducere")):
                    l["r"], l["f"] = r, fel
                l["d"] = max(l["d"], direct)
                l["ev"] = (l["ev"] + ev)[:3]
            else:
                l = {"s": key[0], "t": key[1], "n": n, "d": direct, "r": r if direct else "mențiune", "f": fel, "ev": ev}
                seen_pp[key] = l
                links.append(l)

    rel = [r for r in cfg.get("relatii", []) if r["sus"] in ent_rx and r["jos"] in ent_rx]
    links = apply_hierarchy(links, rel, {e["id"]: e["nume"] for e in ents})
    used = {l["t"] for l in links} | {l["s"] for l in links}
    nodes = [n for n in nodes if n["tip"] == "sanctionat" or n["id"] in used]
    ierarhie = [{"s": r["sus"], "t": r["jos"], "r": r["rol"], "sursa": re.sub(r"^utilizator: ", "", r.get("sursa", ""))}
                for r in rel if r["sus"] in used and r["jos"] in used]
    for n in nodes:
        if n["tip"] == "sanctionat":
            n["var"] = [v for v in (persons_by_id.get(n["id"], {}).get("variants") or []) if v != n["nume"]][:6]
    used_ids = {n["id"] for n in nodes}
    evenimente = [e for e in evenimente if all(m in used_ids for m in e["m"])]
    return {"tipuri": cfg["tipuri"], "noduri": nodes, "legaturi": links, "ierarhie": ierarhie, "evenimente": evenimente}


DATA = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.((?:19|20)\d{2})\b|(?<![/\d.])\b((?:19[89]|20[0-2])\d)\b(?![/\d])")


SOURCE_LIST = re.compile(r"\b(?:Regulamentul|Decizia|Comunicatul|Hotărârea|Ordinul|Raportul|Rezoluția)\b")


NASTERE = re.compile(r"(născut|născută|nascut|nașterii|nasterii|naștere|data de naștere|born|DOB|рожд|родил)\W*(?:\w+\W+){0,3}$", re.I)


def events(pid, sents, ent_rx, pers_rx, limit=60):
    """Hiper-muchii temporale: o frază datată din fișă care leagă persoana de una sau mai multe entități.

    Fiecare eveniment = {p: persoana, d: data (AAAA-LL-ZZ sau AAAA), m: entitățile/persoanele din frază, t: fraza}.
    """
    out, seen = [], set()
    for s in sents:
        if len(SOURCE_LIST.findall(s)) >= 3:  # o listă de surse („Regulamentul… Decizia… Comunicatul…”), nu un eveniment
            continue
        # data nașterii nu e un eveniment („născut la 06.12.1981”, „Data nașterii 06.12.1981”): se ia următoarea dată din frază
        if re.match(r"\s*(data (și|si) locul nașterii|data nașterii|data nasterii|născut|născută)", s, re.I):  # rândul „Data nașterii | …”
            continue
        m = next((x for x in DATA.finditer(s) if not NASTERE.search(s[max(0, x.start() - 45):x.start()])
                  and not re.match(r"\W*(se naște|s-a născut|a născut)", s[x.end():x.end() + 20], re.I)), None)
        if not m:
            continue
        if m.group(3):
            d = "%s-%02d-%02d" % (m.group(3), int(m.group(2)), int(m.group(1)))
        else:
            d = m.group(4)
        if int(d[:4]) > 2026:
            continue
        mem = sorted([k for k, rx in ent_rx.items() if rx.search(s)] + [k for k, rx in pers_rx.items() if rx.search(s)])
        if not mem:
            continue
        key = (d, tuple(mem))
        if key in seen:
            continue
        seen.add(key)
        out.append({"p": pid, "d": d, "m": mem, "t": s if len(s) <= 260 else s[:257].rsplit(" ", 1)[0] + "…"})
        if len(out) >= limit:
            break
    return out


def apply_hierarchy(links, rel, names):
    """Direct/indirect după rol, pe ierarhia dintre entități (ex. Telesistem TV administrează Accent TV).

    - rol de conducere/administrare la entitatea de SUS => legătura cu entitatea de JOS e indirectă, „prin <sus>”;
    - rol editorial (redactor-șef, prezentator) la entitatea de JOS => legătura cu cea de SUS e indirectă, „prin <jos>”.
    Dacă persoana are un rol propriu de același fel la ambele entități, ambele rămân directe.
    Legătura lipsă din fișă se adaugă ca indirectă (n=0), cu explicația ierarhiei.
    """
    by = {(l["s"], l["t"]): l for l in links}
    persons = sorted({l["s"] for l in links if l["t"] in names})
    for r in rel:
        if not r.get("propaga"):
            continue
        sus, jos = r["sus"], r["jos"]
        for p in persons:
            a, b = by.get((p, sus)), by.get((p, jos))
            # rolul găsit la ambele entități din aceeași frază („prezentator la Sputnik, parte a Rossiya Segodnya”)
            # aparține doar uneia dintre ele
            def own(x, y):
                return x and x["f"] in ("conducere", "editorial") and not (y and y["r"] == x["r"])
            if a and a["f"] == "conducere" and not own(b, a):
                via, tinta, expl = sus, jos, "%s %s %s" % (names[sus], r["rol"], names[jos])
            elif b and b["f"] == "editorial" and not own(a, b):
                via, tinta, expl = jos, sus, "%s %s %s" % (names[sus], r["rol"], names[jos])
            else:
                continue
            l = by.get((p, tinta))
            if not l:
                l = {"s": p, "t": tinta, "n": 0, "ev": []}
                links.append(l)
                by[(p, tinta)] = l
            l.update(d=0, r="prin " + names[via], f="", via=via)
            l["ev"] = ["Legătură indirectă: rolul persoanei este la %s; %s." % (names[via], expl)] + l["ev"][:2]
    return links
