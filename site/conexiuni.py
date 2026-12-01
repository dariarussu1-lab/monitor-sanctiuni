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
    for c in order:
        path = os.path.join(fise_dir, c["id"] + ".html")
        if not os.path.exists(path):
            continue
        sents = sentences(fisa_text(path))
        text = "\n".join(sents)
        for e in ents:
            n = len(ent_rx[e["id"]].findall(text))
            if n:
                links.append({"s": c["id"], "t": e["id"], "n": n, "d": 1 if is_direct(sents, ent_rx[e["id"]]) else 0,
                              "ev": evidence(sents, ent_rx[e["id"]])})
        for other in order:
            if other["id"] == c["id"]:
                continue
            n = len(prx[other["id"]].findall(text))
            if not n:
                continue
            key = tuple(sorted((c["id"], other["id"])))
            ev = [("Din fișa %s: " % c["nume"]) + s for s in evidence(sents, prx[other["id"]], 1)]
            direct = 1 if is_direct(sents, prx[other["id"]]) else 0
            if key in seen_pp:
                l = seen_pp[key]
                l["n"] += n
                l["d"] = max(l["d"], direct)
                l["ev"] = (l["ev"] + ev)[:3]
            else:
                l = {"s": key[0], "t": key[1], "n": n, "d": direct, "ev": ev}
                seen_pp[key] = l
                links.append(l)

    used = {l["t"] for l in links} | {l["s"] for l in links}
    nodes = [n for n in nodes if n["tip"] == "sanctionat" or n["id"] in used]
    return {"tipuri": cfg["tipuri"], "noduri": nodes, "legaturi": links}
