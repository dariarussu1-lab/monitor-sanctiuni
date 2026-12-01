#!/usr/bin/env python3
"""Extrage conținutul registrului OSINT 2026 (fișierul HTML mare) în site/continut/.

Se rulează doar când registrul se schimbă:
    python3 site/extrage_registru.py Registru_OSINT_2026.html

Rezultat (în site/continut/):
    fise/<id>.html        fișa completă a fiecărei persoane (linkuri interne refăcute pentru site)
    portrete/<id>.<ext>   fotografia de portret (prima imagine din fișă)
    pagini/*.html         raportul, actele normative, evenimentele comune, distribuția
    meta.json             catalogul (nume, categorie, rezumat, statistici)
    cautare.json          textul fișelor, pentru căutare
    surse.json            indexul surselor
    registru_original.xlsx  registrul Excel inclus în registru
Doar biblioteca standard Python.
"""
import base64
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "site", "continut")
PAGINI = {"report": "raport", "legal": "acte", "events": "evenimente", "dist": "distributie"}


def grab(src, name):
    marker = "const " + name + "="
    i = src.find(marker)
    if i < 0:
        return None
    return json.JSONDecoder().raw_decode(src, i + len(marker))[0]


def person_ids():
    ids = {}
    for f in glob.glob(os.path.join(ROOT, "data", "persons", "*.json")):
        with open(f, encoding="utf-8") as fh:
            p = json.load(fh)
        ids[str(p["n"])] = p["id"]
    return ids


def make_rewriter(ids):
    def target(route, anchor):
        if route == "home":
            path = "/"
        elif route == "sources":
            path = "/registru/surse.html"
        elif route in PAGINI:
            path = "/registru/%s.html" % PAGINI[route]
        else:
            m = re.match(r"fisa-(\d+)$", route)
            key = str(int(m.group(1))) if m else None
            if key not in ids:
                return None
            path = "/fise/%s.html" % ids[key]
        return path + ("#" + anchor if anchor else "")

    def fix_tag(m):
        tag = m.group(0)
        h = re.search(r'href="Registru_OSINT_2026_SSOT\.html#([^"]*)"', tag)
        if h:
            route, _, anchor = h.group(1).partition(":")
            t = target(route, anchor)
            if t:
                tag = tag.replace(h.group(0), 'href="%s"' % t)
        # fără interceptarea făcută de portalul vechi (iframe)
        tag = re.sub(r'\s+data-portal-(route|anchor)="[^"]*"', "", tag)
        return tag

    def rewrite(html):
        return re.sub(r"<a\b[^>]*>", fix_tag, html)

    return rewrite


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as fh:
        src = fh.read()
    docs, meta = grab(src, "DOCS"), grab(src, "META")
    sources, book = grab(src, "SOURCES"), grab(src, "BOOK")
    if not docs or not meta:
        sys.exit("Nu găsesc DOCS/META în fișier: este registrul corect?")
    ids = person_ids()
    rewrite = make_rewriter(ids)
    for sub in ("fise", "portrete", "pagini"):
        os.makedirs(os.path.join(OUT, sub), exist_ok=True)

    catalog, cautare = [], {}
    for m in meta:
        key = str(m["n"])
        pid = ids.get(key)
        if not pid or key not in docs:
            print("  sar peste", key, m.get("name"))
            continue
        html = rewrite(docs[key])
        # portretul = prima imagine din fișă; îl scoatem într-un fișier separat
        img = re.search(r'<img\b[^>]*src="data:image/(png|jpeg|jpg|webp);base64,([^"]+)"[^>]*>', html)
        portret = None
        if img:
            ext = "jpg" if img.group(1) in ("jpeg", "jpg") else img.group(1)
            portret = "%s.%s" % (pid, ext)
            with open(os.path.join(OUT, "portrete", portret), "wb") as fh:
                fh.write(base64.b64decode(img.group(2)))
            tag = img.group(0).replace("data:image/%s;base64,%s" % (img.group(1), img.group(2)),
                                       "/portrete/" + portret)
            tag = tag.replace("<img", "<img data-portret", 1)
            html = html[:img.start()] + tag + html[img.end():]
        with open(os.path.join(OUT, "fise", pid + ".html"), "w", encoding="utf-8") as fh:
            fh.write(html)
        catalog.append({
            "n": m["n"], "id": pid, "nume": m["name"], "categorie": m.get("cat", ""),
            "rezumat": m.get("summary", ""), "linkuri": m.get("links", 0),
            "sectiuni": m.get("sections", 0), "imagini": m.get("images", 0), "portret": portret,
        })
        cautare[pid] = re.sub(r"\s+", " ", m.get("search", "")).strip()

    for key, name in PAGINI.items():
        if key in docs:
            with open(os.path.join(OUT, "pagini", name + ".html"), "w", encoding="utf-8") as fh:
                fh.write(rewrite(docs[key]))

    def dump(name, obj):
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)

    dump("meta.json", catalog)
    dump("cautare.json", cautare)
    if sources:
        dump("surse.json", [{"url": s["url"], "fise": [ids.get(str(int(d)), d) if str(d).isdigit() else d
                                                         for d in s.get("docs", [])]} for s in sources])
    if book:
        with open(os.path.join(OUT, "registru_original.xlsx"), "wb") as fh:
            fh.write(base64.b64decode(book))
    print("Gata: %d fișe în %s" % (len(catalog), OUT))


if __name__ == "__main__":
    main()
