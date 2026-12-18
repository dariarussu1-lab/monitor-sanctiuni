"""Registrul ca fișier Excel (.xlsx), scris doar cu biblioteca standard Python.

Prima foaie, „Integrator”, are câte un rând pe persoană. Urmează câte o foaie pentru fiecare persoană
(profil, conținutul fișei pe secțiuni, conexiuni, evenimente datate, mențiuni în presă, surse) și,
la final, foile „Știri_toate”, „Conexiuni_toate” și „Conturi_toate” (conturile Telegram și rețele sociale proprii). Formatul urmează exportul Telegram dat ca exemplu:
antet îngroșat pe fundal albastru-deschis, primul rând înghețat, filtre pe coloane, linkuri active.
"""
import re
import zipfile
from xml.sax.saxutils import escape

_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
_BAD_NAME = re.compile(r"[\[\]:*?/\\]")

# stiluri: 0 normal, 1 antet, 2 text lung (încadrat), 3 link extern, 4 link intern (altă foaie)
STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>
<font><u/><sz val="11"/><color rgb="FF0563C1"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><gradientFill degree="90"><stop position="0"><color rgb="FFBDD7EE"/></stop><stop position="1"><color rgb="FFFFFFFF"/></stop></gradientFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>
<border><left/><right/><top/><bottom style="thin"><color rgb="FF9BB7D4"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"><alignment vertical="top"/></xf></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def sheet_name(name, used):
    base = _BAD_NAME.sub(" ", name).strip()[:31] or "Foaie"
    out, i = base, 2
    while out.lower() in used:
        suf = " (%d)" % i
        out, i = base[:31 - len(suf)] + suf, i + 1
    used.add(out.lower())
    return out


class Sheet:
    """O foaie: antet + rânduri. Valorile pot fi text, număr sau (text, url) / (text, '#Foaie')."""

    def __init__(self, name, headers, widths, wrap=()):
        self.name, self.headers, self.widths, self.wrap = name, headers, widths, set(wrap)
        self.rows = []

    def add(self, *vals):
        self.rows.append(vals)

    def xml(self):
        links, out = [], []
        out.append('<row r="1" ht="30" customHeight="1">%s</row>' % "".join(
            '<c r="%s1" s="1" t="inlineStr"><is><t>%s</t></is></c>' % (col(j), escape(h))
            for j, h in enumerate(self.headers, 1)))
        for i, vals in enumerate(self.rows, 2):
            cells = []
            for j, v in enumerate(vals, 1):
                ref = "%s%d" % (col(j), i)
                if v is None or v == "":
                    continue
                if isinstance(v, tuple):
                    text, target = v
                    if target:
                        links.append((ref, target))
                    style = 4 if target.startswith("#") else 3
                    v = text
                elif isinstance(v, bool):
                    v, style = ("da" if v else "nu"), 0
                else:
                    style = 2 if j - 1 in self.wrap else 0
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cells.append('<c r="%s" s="%d"><v>%s</v></c>' % (ref, style, v))
                else:
                    t = _ILLEGAL.sub("", str(v))[:32000]
                    cells.append('<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                                 % (ref, style, escape(t)))
            out.append('<row r="%d">%s</row>' % (i, "".join(cells)))
        last = "%s%d" % (col(len(self.headers)), max(1, len(self.rows) + 1))
        cols = "".join('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (j, j, w)
                       for j, w in enumerate(self.widths, 1))
        hl, rels = "", []
        if links:
            parts = []
            for k, (ref, target) in enumerate(links, 1):
                if target.startswith("#"):
                    parts.append('<hyperlink ref="%s" location="%s"/>' % (ref, escape("'%s'!A1" % target[1:], {'"': "&quot;"})))
                else:
                    rid = "rId%d" % k
                    parts.append('<hyperlink ref="%s" r:id="%s"/>' % (ref, rid))
                    rels.append('<Relationship Id="%s" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                                'Target="%s" TargetMode="External"/>' % (rid, escape(target, {'"': "&quot;"})))
            hl = "<hyperlinks>%s</hyperlinks>" % "".join(parts)
        xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
               'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
               '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
               '</sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/><cols>%s</cols><sheetData>%s</sheetData>'
               '<autoFilter ref="A1:%s"/>%s</worksheet>') % (cols, "".join(out), last, hl)
        rels_xml = None
        if rels:
            rels_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
                        % "".join(rels))
        return xml, rels_xml


def write_xlsx(path, sheets, title=""):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        n = len(sheets)
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" '
                             'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i
                             for i in range(1, n + 1)) + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   '</Relationships>')
        z.writestr("docProps/core.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title></cp:coreProperties>' % escape(title))
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>%s</sheets>'
                   '<definedNames>%s</definedNames></workbook>'
                   % ("".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(s.name, {'"': "&quot;"}), i, i)
                              for i, s in enumerate(sheets, 1)),
                      "".join('<definedName name="_xlnm._FilterDatabase" localSheetId="%d" hidden="1">\'%s\'!$A$1:$%s$%d</definedName>'
                              % (i, escape(s.name.replace("'", "''")), col(len(s.headers)), max(1, len(s.rows) + 1))
                              for i, s in enumerate(sheets))))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s'
                   '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   '</Relationships>' % ("".join(
                       '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                       'Target="worksheets/sheet%d.xml"/>' % (i, i) for i in range(1, n + 1)), n + 1))
        z.writestr("xl/styles.xml", STYLES)
        for i, s in enumerate(sheets, 1):
            xml, rels = s.xml()
            z.writestr("xl/worksheets/sheet%d.xml" % i, xml)
            if rels:
                z.writestr("xl/worksheets/_rels/sheet%d.xml.rels" % i, rels)


# ---------------------------------------------------------------- conținutul registrului

def fisa_sections(lines):
    """Împarte textul fișei pe secțiunile numerotate (2.1., 2.2. ...)."""
    out, cur = [], None
    rx = re.compile(r"^\d\.\d{1,2}(?:\.\d{1,2})?\.\s+\S")
    for l in lines:
        if rx.match(l) and len(l) < 140:
            cur = [l, []]
            out.append(cur)
        elif cur is not None:
            cur[1].append(l)
    # cuprinsul fișei repetă titlurile fără conținut: păstrăm ultima apariție cu text
    seen, res = {}, []
    for t, body in out:
        if body:
            seen[t] = body
    for t, body in out:
        if t in seen and seen[t] is body:
            res.append((t, body))
    return res


def ro(d):
    """2026-12-02 -> 02.12.2026"""
    d = (d or "")[:10]
    return "%s.%s.%s" % (d[8:10], d[5:7], d[:4]) if re.match(r"\d{4}-\d\d-\d\d$", d) else d


def build(path, title, site_url, catalog, pers, ment, count30, cx, fisa_lines, disclaimer, conexe=(), publicatie=None,
          nivel=None, niveluri=None):
    niv = nivel or (lambda x: "")
    pub = (lambda x: (publicatie or (lambda y: y.get("publicatie", "")))(x) + ((" · " + niv(x)) if niv(x) else ""))
    """Construiește fișierul Excel al registrului. fisa_lines(pid) -> liniile de text ale fișei."""
    used = {"integrator", "știri_toate", "conexiuni_toate", "niveluri_surse"}
    noduri = {n["id"]: n for n in cx.get("noduri", [])}
    tipuri = cx.get("tipuri", {})
    leg = cx.get("legaturi", [])
    evs = cx.get("evenimente", [])
    pcs = sorted(catalog, key=lambda c: int(c["n"]))
    # persoanele conexe (nesancționate) vin după cele sancționate, cu ID-urile lor (A01, A02…), apoi organizațiile (O01, O02…)
    toate = [("%02d" % i, c, False) for i, c in enumerate(pcs, 1)] + [(str(c["n"]), c, True) for c in conexe]
    pcs = [c for _, c, _ in toate]
    names = {}
    for nr, c, _ in toate:
        names[c["id"]] = sheet_name("%s %s" % (nr, c["nume"]), used)

    def other(l, pid):
        return l["t"] if l["s"] == pid else l["s"]

    integ = Sheet("Integrator",
                  ["ID", "Nume", "Foaie", "Categorie", "Rezumat", "Data_nașterii", "Cetățenie", "Variante_nume",
                   "Ediția_registrului", "Nr_articole_total", "Nr_articole_30_zile", "Ultima_mențiune", "Nr_conexiuni",
                   "Conexiuni_principale", "Nr_evenimente_datate", "Nr_surse_oficiale", "Pagina_site", "Fișa_completă", "Statut"],
                  [6, 24, 22, 22, 60, 13, 26, 36, 12, 10, 10, 13, 10, 50, 11, 10, 16, 16, 26], wrap=(4, 7, 13))
    sheets = [integ]
    for nr, c, conex in toate:
        pid, p, ms = c["id"], pers.get(c["id"], {}), ment.get(c["id"], [])
        mine = [l for l in leg if pid in (l["s"], l["t"])]
        mine.sort(key=lambda l: (-int(bool(l.get("d"))), -l.get("n", 0)))
        top = ", ".join("%s (%s)" % (noduri.get(other(l, pid), {}).get("nume", other(l, pid)), l.get("r") or "legătură")
                        for l in mine[:6])
        ev = [e for e in evs if e.get("p") == pid]
        statut = c.get("statut") if c.get("organizatie") else ("Persoană conexă (nesancționată)" if conex else (p.get("statut") or "Sancționat"))
        integ.add(nr, c["nume"], (names[pid], "#" + names[pid]), c.get("categorie", ""), c.get("rezumat", ""),
                  p.get("birth_date", ""), p.get("citizenship", ""), ", ".join(p.get("variants", [])),
                  p.get("registry_edition", ""), len(ms), count30(pid),
                  ro(ms[0].get("data")) if ms else "", len(mine), top, len(ev), len(p.get("sources", [])),
                  ("deschide", "%s/persoane/%s/" % (site_url, pid)), ("deschide", "%s/fise/%s.html" % (site_url, pid)), statut)

        sh = Sheet(names[pid], ["Secțiune", "Element", "Data", "Conținut", "Detaliu", "Sursa", "Link"],
                   [22, 30, 12, 80, 34, 18, 16], wrap=(1, 3, 4))
        sh.add("Profil", "Înapoi la foaia integratoare", "", ("Integrator", "#Integrator"), "", "", "")
        for k, v in [("ID", nr), ("Nume", c["nume"]), ("Statut", statut), ("Categorie", c.get("categorie", "")),
                     ("Rezumat", c.get("rezumat", "")), ("Data nașterii", p.get("birth_date", "")),
                     ("Cetățenie", p.get("citizenship", "")), ("Variante ale numelui", ", ".join(p.get("variants", []))),
                     ("Ediția registrului", p.get("registry_edition", "")),
                     *[(l, v) for l, v in (c.get("date_identificare") or [])],
                     ("De ce e monitorizat" + ("ă" if c.get("organizatie") else ""), c.get("motiv_monitorizare", "")),
                     ("Articole în presă (total / 30 de zile)", "%d / %d" % (len(ms), count30(pid))),
                     ("Notă", disclaimer)]:
            if v:
                sh.add("Profil", k, "", v, "", "", "")
        for b in c.get("biografie", []):  # biografie cronologică (sancționați și conexe) cu sursele fiecărui punct
            sx = b.get("surse", [])
            sh.add("Biografie", "condamnare definitivă" if b.get("condamnare") else ("acuzare" if b.get("acuzare") else ""), b.get("data", ""), b.get("text", ""), "",
                   ", ".join(x["titlu"] for x in sx), ("link", sx[0]["url"]) if sx else "")
        cr = c.get("conturi") or {}
        for x in cr.get("conturi", []):  # conturi publice proprii (Telegram și rețele sociale)
            sh.add("Cont propriu", "%s · %s" % (x["platforma"], x.get("nume") or ""), x.get("creat", ""), x["url"],
                   "%s · %s%s" % (x.get("verificare", ""), x.get("stare", ""), " · %s abonați" % x["abonati"] if x.get("abonati") else ""),
                   ", ".join(y["titlu"] for y in x.get("surse", [])), ("link", x["url"]))
        if cr.get("nota"):
            sh.add("Cont propriu", "Notă", "", cr["nota"], "", "", "")
        for t, body in fisa_sections(fisa_lines(pid)):
            sh.add("Fișă", t, "", "\n".join(body)[:32000], "", "fișa OSINT", ("fișa", "%s/fise/%s.html" % (site_url, pid)))
        for l in mine:
            o = noduri.get(other(l, pid), {})
            sh.add("Conexiune", o.get("nume", other(l, pid)), "", (l.get("ev") or [""])[0],
                   "%s · %s · %s · %d mențiuni" % (tipuri.get(o.get("tip"), {}).get("nume", o.get("tip", "")),
                                                   l.get("r") or "legătură", "directă" if l.get("d") else "indirectă",
                                                   l.get("n", 0)), "fișa OSINT", "")
        for e in ev:
            d = ro(e.get("d", ""))
            sh.add("Eveniment datat", ", ".join(noduri.get(m, {}).get("nume", m) for m in e.get("m", [])), d, e.get("t", ""),
                   "", "fișa OSINT", "")
        for x in ms:
            sh.add("Mențiune în presă", pub(x), ro(x.get("data")), x.get("titlu", ""),
                   ", ".join(x.get("persoane", [])), x.get("tip", ""), ("link", x.get("link", "")) if x.get("link") else "")
        for u in p.get("sources", []):
            sh.add("Sursă oficială", re.sub(r"^https?://(www\.)?", "", u).split("/")[0], "", u, "", "", ("link", u))
        sheets.append(sh)

    stiri = Sheet("Știri_toate", ["Data", "Titlu", "Publicație", "Nivel_sursă", "Persoane", "Foi", "Link"], [12, 90, 20, 11, 40, 30, 16], wrap=(1, 4))
    by = {}
    for c in pcs:
        for x in ment.get(c["id"], []):
            k = x.get("link") or x.get("titlu")
            by.setdefault(k, (x, []))[1].append(c["id"])
    for x, pids in sorted(by.values(), key=lambda t: t[0].get("data", ""), reverse=True):
        stiri.add(ro(x.get("data")), x.get("titlu", ""), (publicatie or (lambda y: y.get("publicatie", "")))(x), niv(x),
                  ", ".join(next(c["nume"] for c in pcs if c["id"] == q) for q in pids),
                  (names[pids[0]], "#" + names[pids[0]]), ("link", x["link"]) if x.get("link") else "")
    sheets.append(stiri)
    if niveluri:
        nv = Sheet("Niveluri_surse", ["Nivel", "Nume", "Ce înseamnă"], [8, 24, 110], wrap=(2,))
        for k, v in niveluri.items():
            nv.add(k, v.get("nume", ""), v.get("descriere", ""))
        sheets.append(nv)

    con = Sheet("Conexiuni_toate", ["De_la", "Către", "Tip_entitate", "Rol", "Directă", "Nr_mențiuni", "Dovadă_din_fișă"],
                [26, 30, 22, 20, 9, 11, 90], wrap=(6,))
    for l in sorted(leg, key=lambda l: (noduri.get(l["s"], {}).get("nume", ""), -l.get("n", 0))):
        a, b = noduri.get(l["s"], {}), noduri.get(l["t"], {})
        con.add((a.get("nume", l["s"]), "#" + names[l["s"]]) if l["s"] in names else a.get("nume", l["s"]),
                b.get("nume", l["t"]), tipuri.get(b.get("tip"), {}).get("nume", b.get("tip", "")),
                l.get("r") or "legătură", bool(l.get("d")), l.get("n", 0), " / ".join(l.get("ev") or []))
    sheets.append(con)
    ct = Sheet("Conturi_toate", ["Persoana", "Platformă", "Cont", "Rol", "Verificare", "Stare", "Abonați", "Dovadă", "Link"],
               [26, 14, 30, 12, 12, 30, 10, 70, 16], wrap=(7,))
    for c in pcs:
        for x in (c.get("conturi") or {}).get("conturi", []):
            ct.add((c["nume"], "#" + names[c["id"]]), x["platforma"], x.get("nume", ""), x.get("rol", ""), x.get("verificare", ""),
                   x.get("stare", ""), x.get("abonati", ""), x.get("dovada", ""), ("link", x["url"]))
    sheets.append(ct)
    write_xlsx(path, sheets, title)
    return len(sheets)


def build_stiri(path, rows, title=""):
    """Excel „Știri pe persoană”: foaia „Toate” (plată, cu coloanele Luna/Persoana/Ton, pentru filtrare și analiză separată)
    + câte o foaie pe persoană. rows: dict-uri cu cheile luna, id, persoana, data, titlu, titlu_original, publicatie, nivel,
    ton, telegram, link, alte."""
    heads = ["Luna", "Data", "Persoana", "ID", "Titlu", "Titlu_original", "Publicație", "Nivel_sursă", "Ton", "Telegram", "Link", "Alte_publicații"]
    widths = [9, 12, 24, 6, 90, 60, 22, 10, 10, 9, 16, 50]

    def vals(r):
        return [r["luna"], ro(r["data"]), r["persoana"], r["id"], r["titlu"], r.get("titlu_original", ""), r["publicatie"], r["nivel"],
                r["ton"], "da" if r.get("telegram") else "", ("link", r["link"]) if r.get("link") else "", r.get("alte", "")]
    allsh = Sheet("Toate", heads, widths, wrap=(4, 5, 11))
    sheets = [allsh]
    used = {"toate"}
    by = {}
    for r in rows:
        allsh.add(*vals(r))
        by.setdefault((r["id"], r["persoana"]), []).append(r)
    for (pid, nume), lst in by.items():
        sh = Sheet(sheet_name("%s %s" % (pid, nume), used), heads, widths, wrap=(4, 5, 11))
        for r in lst:
            sh.add(*vals(r))
        sheets.append(sh)
    write_xlsx(path, sheets, title)
    return len(sheets)
