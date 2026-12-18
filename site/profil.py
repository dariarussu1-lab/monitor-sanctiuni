"""Pagina de profil a unei persoane, în stil „dosar”: antet întunecat cu portret, insigne, contoare animate,
file (Prezentare, Cronologie, Rețea, Presă, Fișă, Verificări), mini-graf interactiv al conexiunilor (Cytoscape,
inclus local), cronologie filtrabilă pe ani, căutare în știri. Totul funcționează offline și pe telefon."""
import html
import json
import re

E = html.escape

# iconițe SVG simple (linie), ca să nu depindem de biblioteci externe
ICON = {
    "id": '<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>',
    "cal": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/>',
    "flag": '<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>',
    "tag": '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.5"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5M16 4.5a3.5 3.5 0 0 1 0 7M18 14.8c2 .8 3.4 2.6 4 5.2"/>',
    "book": '<path d="M4 19V5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zm0 0a2 2 0 0 0 2 2h13"/>',
    "news": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h10M7 12h10M7 16h6"/>',
    "net": '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="18" r="2.5"/><circle cx="19" cy="18" r="2.5"/><path d="M11 7.3 6.2 15.8M13 7.3l4.8 8.5M7.5 18h9"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "doc": '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6M9 13h8M9 17h8"/>',
    "shield": '<path d="M12 3 4 6v6c0 5 3.4 8.4 8 9 4.6-.6 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "link": '<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/>',
}


def ic(name, cls="ic"):
    return ('<svg class="%s" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>' % (cls, ICON[name]))


# legături interne (completate de build.py): numele persoanelor/organizațiilor → profilul lor, și organizațiile fiecărei persoane
NUME_LINK = []   # [(nume afișat, id profil)]
ORG_LEG = {}     # id persoană → [(id organizație, nume organizație, rolul, potrivit fișei organizației)]


def link_nume(h, sine=None):
    """În textul deja escapat, pune link spre profil pe numele cunoscute (persoane din registru, conexe, organizații)."""
    perechi = [(E(n), pid) for n, pid in NUME_LINK if pid != sine]
    if not perechi:
        return h
    dict_ = {}
    for n, pid in perechi:
        dict_.setdefault(n, pid)
    rx = re.compile("|".join(re.escape(n) for n in sorted(dict_, key=len, reverse=True)))
    return rx.sub(lambda m: '<a class="in-link" href="/persoane/%s/">%s</a>' % (dict_[m.group(0)], m.group(0)), h)


REGIM = {"ue": "UE", "sua": "SUA", "uk": "Regatul Unit", "canada": "Canada", "elvetia": "Elveția", "md-national": "R. Moldova"}


def fisa_sectiuni(doc):
    """Secțiunile fișei: (ancoră, titlu, text scurt)."""
    out = []
    for m in re.finditer(r'<section\b([^>]*)>\s*(?:<(?!/?section|h2)[^>]*>\s*)*<h2[^>]*>(.*?)</h2>(.*?)</section>', doc, re.S):
        a = re.search(r'\bid="([^"]+)"', m.group(1))
        txt = re.sub(r"<(style|script)\b.*?</\1>", " ", m.group(3), flags=re.S)
        txt = html.unescape(re.sub(r"<[^>]+>", " ", txt))
        txt = re.sub(r"\s+", " ", txt).strip()
        out.append((a.group(1) if a else "", html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip(), txt))
    return out


def ro(d):
    d = (d or "")[:10]
    return "%s.%s.%s" % (d[8:10], d[5:7], d[:4]) if re.match(r"\d{4}-\d\d-\d\d$", d) else d


CONT_CSS = ""  # stilul tabelului de conturi, completat de build.py (același ca în fișă)


def _txt_fisa(e):
    return re.sub(r"^\d\d\.\d\d\.\d{4}\s*[—–-]\s*", "", e["t"])


NIV_TITLU = {}  # „A2” -> „A2 · Presă independentă: …”, completat de build.py din niveluri_surse.json


def niv(lvl):
    """Insigna nivelului sursei (A1–A5)."""
    return ' <span class="niv n%s" title="%s">%s</span>' % (E(lvl), E(NIV_TITLU.get(lvl, lvl)), E(lvl)) if lvl else ""


RUS = ' <i title="Presă de stat a Federației Ruse">(presă de stat rusă)</i>'


def presa_meta(e):
    """Publicația (cu marcajele „presă de stat rusă” / „neverificat”) și „scriu și” pentru un eveniment din presă."""
    m = E(e.get("pub", "")) + (RUS if e.get("rus") else "") + niv(e.get("niv"))
    if e.get("tg"):
        m += ' · <i title="Postare Telegram, neverificată editorial">neverificat</i>'
    if e.get("alte"):
        m += " · scriu și " + ", ".join('<a href="%s" rel="noopener" target="_blank">%s</a>%s' % (E(y["link"]), E(y["pub"]), (RUS if y.get("rus") else "") + niv(y.get("niv")))
                                       for y in e["alte"])
    return m


def _chip_sursa(k, e):
    if k == "fisa":
        return '<span class="chip src-f">fișă</span>'
    return '<span class="chip src-p%s">%s</span>' % (" tg" if e.get("tg") else "", "Telegram" if e.get("tg") else "presă")


def mini_ev(k, e):
    d = E(e["d"] if len(e["d"]) == 4 else ro(e["d"]))
    if k == "fisa":
        return '<div class="mini-ev"><b>%s</b> %s %s</div>' % (d, _chip_sursa(k, e), E(_txt_fisa(e)))
    return ('<div class="mini-ev"><b>%s</b> %s<i class="tr-dot %s"></i><a href="%s" rel="noopener" target="_blank">%s</a>'
            '<span class="muted small"> · %s</span></div>' % (d, _chip_sursa(k, e), E(e.get("ton", "neu")), E(e["link"]), E(e["t"]), presa_meta(e)))


def tl_item(k, e, noduri):
    d = E(e["d"] if len(e["d"]) == 4 else ro(e["d"]))
    if k == "fisa":
        corp = E(_txt_fisa(e)) + "".join('<span class="chip">%s</span>' % E(noduri.get(x, {}).get("nume", x)) for x in e.get("m", [])[:6])
    else:
        corp = ('<i class="tr-dot %s"></i><a href="%s" rel="noopener" target="_blank">%s</a><div class="muted small">%s</div>'
                % (E(e.get("ton", "neu")), E(e["link"]), E(e["t"]), presa_meta(e)))
    return ('<div class="tl-i" data-y="%s" data-s="%s"><div class="tl-d">%s %s</div><div class="tl-b">%s</div></div>'
            % (e["d"][:4], k, d, _chip_sursa(k, e), corp))


def cod_dosar(c):
    """Numărul fișei (același pe card, în antetul profilului și în fișa completă): 47, A01, O22 — nu poziția în listă."""
    n = str(c.get("n", ""))
    return "%02d" % int(n) if n.isdigit() else n


def build(i, n_total, c, p, ms, n30, cx, fisa_doc, avatar_html, news_item, registre_rows, disclaimer, azi, subiecte=None, conex=False, bio=None, conturi=None, regimuri_liste=None, presa_ev=None, org=False):
    pid = c["id"]
    noduri = {n["id"]: n for n in cx.get("noduri", [])}
    tipuri = cx.get("tipuri", {})
    mine = [l for l in cx.get("legaturi", []) if pid in (l["s"], l["t"])]
    other = lambda l: l["t"] if l["s"] == pid else l["s"]
    regimuri = sorted({REGIM.get(other(l), noduri.get(other(l), {}).get("nume", ""))
                       for l in mine if noduri.get(other(l), {}).get("tip") == "sanctiuni"})
    regimuri = sorted(set(regimuri) | set(regimuri_liste or ()))  # + listele oficiale citite de monitor
    if org:  # organizație: doar sancțiunile ei înseși (din organizatii.json și din listele oficiale), nu ale membrilor din fișă
        regimuri = sorted(set(c.get("regimuri") or ()) | set(regimuri_liste or ()))
    elif conex:  # o persoană conexă nu are regimuri de sancțiuni, chiar dacă fișa menționează UE
        regimuri = []
    evs = sorted([e for e in cx.get("evenimente", []) if e.get("p") == pid], key=lambda e: e.get("d", ""), reverse=True)
    pev = presa_ev or []  # subiectele de presă ca evenimente datate (build.evenimente_presa), cele mai noi întâi
    secs = fisa_sectiuni(fisa_doc)
    surse = p.get("sources", [])

    # ---------------- antet
    badges = "".join('<span class="bdg red">%s Sancțiuni %s</span>' % (ic("shield", "ic s"), E(r)) for r in regimuri)
    if org:  # organizație monitorizată: insignele ei (ex. „Declarat neconstituțional”) + sancțiunile proprii, dacă are
        badges += "".join('<span class="bdg">%s</span>' % E(x) for x in c.get("insigne", []))
    elif conex:  # persoană conexă: nu este sancționată
        badges = '<span class="bdg">Nesancționat · vizat indirect</span>'
    badges += '<span class="bdg">%s</span>' % E(c.get("categorie", ""))
    if n30:
        badges += '<span class="bdg amber"><i class="pulse"></i>%d mențiuni în 30 de zile</span>' % n30
    head = ('<section class="dos-head"><div class="dos-grid"></div>'
            '<div class="dos-por">%s<span class="dos-scan"></span></div>'
            '<div class="dos-id"><div class="dos-code">DOSAR %s · %s</div><h1>%s</h1>'
            '<div class="dos-bdgs">%s</div><p class="dos-lead">%s</p>'
            '<div class="dos-act"><a class="btn" href="/fise/%s.html">%s Deschide fișa completă</a>'
            '<button class="btn ghost" data-go="presa">%s Mențiuni în presă (%d)</button>'
            '<button class="btn ghost" data-go="retea">%s Rețeaua de legături</button></div></div></section>'
            % (avatar_html, E(cod_dosar(c)), E(pid.split("-", 1)[1].replace("-", " ").upper()), E(c["nume"]), badges,
               link_nume(E(c.get("rezumat", "")), pid), pid, ic("doc"), ic("news"), len(ms), ic("net")))

    # ---------------- contoare
    last = ro(ms[0]["data"]) if ms else "—"
    kpis = [("news", len(ms), "mențiuni presă"), ("clock", n30, "ultimele 30 de zile"),
            ("net", len(mine), "conexiuni în fișe"), ("cal", len(evs) + len(pev), "evenimente datate"), ("book", len(surse), "surse oficiale")]
    kpi = '<div class="kpis">%s<div class="kpi"><span>%s ultima mențiune</span><b>%s</b></div></div>' % (
        "".join('<div class="kpi"><span>%s %s</span><b data-count="%d">%d</b></div>' % (ic(a), E(t), v, v) for a, v, t in kpis),
        ic("clock"), E(last))

    # ---------------- prezentare: carduri cu date
    facts = [("id", "ID registru", cod_dosar(c)), ("tag", "Categorie", c.get("categorie", ""))]
    for l, v in (c.get("date_identificare") or []) if org else ():  # organizații: înființare, sediu, statut…
        if l not in ("Denumire", "Sancțiuni"):
            facts.append(("book" if l in ("Temei legal", "Statut") else ("cal" if l in ("Înființare", "Redenumire", "Ultimele alegeri") else "tag"), l, v))
    if p.get("birth_date"):
        facts.append(("cal", "Data nașterii", p["birth_date"]))
    if p.get("birth_place"):  # completat din „Date lipsă” (date_lipsa.py), după aprobare
        facts.append(("flag", "Locul nașterii", p["birth_place"]))
    if p.get("citizenship"):
        facts.append(("flag", "Cetățenie", p["citizenship"]))
    if p.get("registry_edition"):
        facts.append(("book", "Ediția registrului", p["registry_edition"]))
    if regimuri:
        facts.append(("shield", "Regimuri de sancțiuni", ", ".join(regimuri)))
    cards = "".join('<div class="fc">%s<div><span>%s</span><b>%s</b></div></div>' % (ic(a), E(l), link_nume(E(v), pid)) for a, l, v in facts)
    if not org and ORG_LEG.get(pid):  # organizațiile din meniul „Organizații” legate de persoană, cu rolul din fișa organizației
        cards += ('<div class="fc wide">%s<div><span>Organizații asociate</span><b>%s</b></div></div>'
                  % (ic("users"), "<br>".join('<a class="in-link" href="/persoane/%s/">%s</a> <small class="rol">— %s</small>' % (oid, E(on), E(r))
                                              for oid, on, r in ORG_LEG[pid])))
    if conex and c.get("motiv_monitorizare"):  # protecția datelor: de ce e prelucrată o persoană nesancționată
        rev = c.get("revizuire", "")
        rev = ".".join(reversed(rev.split("-"))) if rev else ""
        cards += ('<div class="fc wide">%s<div><span>De ce e monitorizat%s</span><b>%s</b>%s</div></div>'
                  % (ic("id"), "ă" if org else "", link_nume(E(c["motiv_monitorizare"]), pid),
                     ('<span>Următoarea revizuire: %s (%s)</span>' % (E(rev), "se scoate dacă legăturile cu persoanele sancționate dispar" if org
                                                                     else "se scoate dacă legătura dispare sau e achitat definitiv")) if rev else ""))
    if p.get("variants"):
        cards += '<div class="fc wide">%s<div><span>%s</span><b>%s</b></div></div>' % (
            ic("users"), "Denumiri căutate de monitorizare" if org else "Variante ale numelui", " ".join('<em class="var">%s</em>' % E(v) for v in p["variants"]))
    # trendul tonului știrilor pe săptămâni (ultimele 12): cât de vizată e persoana și în ce fel
    import ton
    pts = ton.puncte(subiecte if subiecte is not None else ms, c["nume"])
    sapt = ton.pe_saptamani(pts, azi, 12)
    r30 = ton.rezumat(pts, azi, 30)
    idx = ton.indice(r30)
    ov = ('<div class="cols"><div class="card2"><h3>%s Date de identificare</h3><div class="fcs">%s</div></div>'
          '<div class="card2"><h3>%s Trendul știrilor · 12 săptămâni</h3>%s'
          '<div class="tr-k"><span>Ultimele 30 de zile:</span><span><i class="tr-dot neg"></i><b>%d</b> negative</span>'
          '<span><i class="tr-dot neu"></i><b>%d</b> neutre</span><span><i class="tr-dot poz"></i><b>%d</b> pozitive</span>'
          '<span>indice ton <b class="tr-idx %s">%+d</b></span></div>'
          '<p class="muted small">Subiecte de presă pe săptămâni (același subiect în mai multe publicații o singură dată), după tonul față de persoană: '
          'negativ = sancțiuni, acuzații, dosare, rețineri; pozitiv = achitări, anularea sancțiunilor, sprijin. Clasificare automată după cuvinte-cheie, '
          'orientativă; fără postările din canalele proprii. <a href="/trend/">Compară toate persoanele →</a></p></div></div>'
          % (ic("id"), cards, ic("news"), ton.grafic(sapt), r30["neg"], r30["neu"], r30["poz"],
             "neg" if idx < 0 else ("poz" if idx > 0 else ""), idx))
    if bio:  # biografie cronologică, cu accent pe ce i se reproșează, fiecare punct cu sursele lui
        ov += ('<div class="card2 bio"><h3>%s %s</h3><div class="tl">%s</div>'
               '<p class="muted small">Punctele marcate „acuzare” redau afirmațiile procurorilor, hotărârile nedefinitive sau motivarea '
               'autorităților care au impus sancțiunile; până la o hotărâre definitivă persoana este prezumată nevinovată.</p></div>'
               % (ic("clock"), "Istoric cronologic și acuzații" if org else "Biografie cronologică și acuzații", "".join('<div class="tl-i"><div class="tl-d">%s</div><div class="tl-b">%s%s<div class="bio-src">%s</div></div></div>'
                                       % (E(b.get("data", "")), '<span class="chip acz cd">condamnare definitivă</span> ' if b.get("condamnare")
                                          else ('<span class="chip acz">acuzare</span> ' if b.get("acuzare") else ""), link_nume(E(b.get("text", "")), pid),
                                          " · ".join(('<a href="%s" rel="noopener" target="_blank">%s</a>' % (E(x["url"]), E(x["titlu"])))
                                                     if x.get("url") else E(x["titlu"]) for x in b.get("surse", [])))
                                       for b in bio)))
    if conturi:  # conturile publice proprii (Telegram și rețele sociale), tabelul gata făcut de build.conturi_html
        ov += ('<div class="card2 ct"><h3>%s Conturi Telegram și rețele sociale proprii</h3>%s'
               '<p class="muted small">„Confirmat”: adresa e dată de site-ul oficial al persoanei sau de o sursă de încredere. '
               '„Probabil”: canal public cu numele persoanei, fără confirmare independentă. Postările din canalele Telegram apar la Presă.</p></div>'
               % (ic("users"), conturi))
        ov += '<style>%s</style>' % CONT_CSS
    # cele mai recente evenimente: frazele datate din fișă + subiectele de presă găsite de monitorizare
    toate = sorted([("fisa", e["d"], e) for e in evs] + [("presa", e["d"], e) for e in pev], key=lambda t: t[1], reverse=True)
    if toate:
        ov += ('<div class="card2"><h3>%s Cele mai recente evenimente</h3>%s'
               '<p class="muted small">Din fișa OSINT și din presa găsită de monitorizare (se actualizează la fiecare rulare). '
               'Titlurile de presă redau publicațiile; până la o hotărâre definitivă persoana este prezumată nevinovată.</p>'
               '<button class="lnk" data-go="cron">Toată cronologia →</button></div>' % (
                   ic("clock"), "".join(mini_ev(k, e) for k, _, e in toate[:5])))

    # ---------------- cronologie
    years = sorted({e["d"][:4] for _, _, e in toate}, reverse=True)
    tl = "".join(tl_item(k, e, noduri) for k, _, e in toate)
    surse_btn = ('<span class="flt-sep"></span><button class="sr on" data-s="">Toate sursele</button>'
                 '<button class="sr" data-s="fisa">Fișa (%d)</button><button class="sr" data-s="presa">Presă (%d)</button>'
                 % (len(evs), len(pev))) if evs and pev else ""
    cron = ('<div class="card2"><div class="flt"><button class="yr on" data-y="">Toți anii</button>%s%s</div>'
            '<div class="tl">%s</div><p class="muted small">Fraze datate din fișa OSINT, cu entitățile pe care le leagă, și subiectele de presă '
            'găsite de monitorizare (același subiect din mai multe publicații o singură dată; punctul colorat arată tonul, ca la Trend). '
            'Titlurile de presă redau publicațiile; până la o hotărâre definitivă persoana este prezumată nevinovată.</p></div>'
            % ("".join('<button class="yr" data-y="%s">%s</button>' % (y_, y_) for y_ in years), surse_btn, tl)
            if toate else '<p class="muted">Nu există încă evenimente datate: nici în fișă, nici în presă.</p>')

    # ---------------- rețea: mini-graf + listă
    gn = [{"id": pid, "l": c["nume"], "t": "orgm" if org else ("persoana" if conex else "sanctionat"), "img": noduri.get(pid, {}).get("img", ""), "c": 1}]
    ge, rows = [], []
    for l in sorted(mine, key=lambda l: (-int(bool(l.get("d"))), -l.get("n", 0)))[:40]:
        o = noduri.get(other(l), {})
        if not o:
            continue
        gn.append({"id": o["id"], "l": o.get("nume", o["id"]), "t": o.get("tip"), "img": o.get("img", "")})
        ge.append({"s": pid, "t": o["id"], "r": l.get("r") or "", "d": 1 if l.get("d") else 0, "ev": (l.get("ev") or [""])[0][:400]})
        link = ' <a href="/persoane/%s/">profil →</a>' % o["id"] if o.get("tip") in ("sanctionat", "conex", "orgm") else ""
        rows.append('<div class="cx-r" data-t="%s"><i style="background:%s"></i><b>%s</b><span class="chip">%s</span>'
                    '<span class="muted small">%s · %d mențiuni</span>%s</div>'
                    % (E(o.get("tip", "")), tipuri.get(o.get("tip"), {}).get("culoare", "#64748b"), E(o.get("nume", "")),
                       E(l.get("r") or "legătură"), "directă" if l.get("d") else "indirectă", l.get("n", 0), link))
    legenda = "".join('<span><i style="background:%s"></i>%s</span>' % (v["culoare"], E(v["nume"])) for k, v in tipuri.items()
                      if any(g["t"] == k for g in gn))
    retea = ('<div class="cols net"><div class="card2 dark"><div id="mg"></div><div class="mg-leg">%s</div>'
             '<div id="mg-info" class="muted small">Atinge un nod sau o linie pentru detalii. Trage nodurile, rotița = zoom.</div></div>'
             '<div class="card2"><h3>%s Legături (%d)</h3><input type="search" id="cxq" placeholder="Filtrează legăturile…"><div class="cx-list">%s</div>'
             '<a class="lnk" href="/conexiuni/">Schema completă în Conexiuni →</a></div></div>'
             '<script>window.__MG=%s;</script>'
             % (legenda, ic("net"), len(rows), "".join(rows),
                json.dumps({"n": gn, "e": ge, "col": {k: v["culoare"] for k, v in tipuri.items()}}, ensure_ascii=False).replace("</", "<\\/")))

    # ---------------- presă
    sub = subiecte if subiecte is not None else ms
    if ms:
        presa = ('<div class="card2"><div class="flt"><input type="search" id="nq" placeholder="Caută în titluri, publicații…">'
                 '<span class="muted small" id="nqi">%d subiecte din %d articole · %d articole în ultimele 30 de zile</span></div>'
                 '<ul class="news" id="nl">%s</ul>%s</div>'
                 % (len(sub), len(ms), n30, "".join(news_item(x) for x in sub[:200]),
                    '<p class="muted small">Afișate cele mai recente 200 din %d.</p>' % len(sub) if len(sub) > 200 else ""))
    else:
        presa = '<p class="muted">Monitorizarea nu a găsit încă mențiuni pentru această persoană.</p>'

    # ---------------- fișa pe secțiuni (acordeon)
    fisa = "".join('<details class="acc"><summary><span>%s</span>%s</summary><p>%s</p><a class="lnk" href="/fise/%s.html%s">Deschide secțiunea în fișă →</a></details>'
                   % (E(t), '<em>%d cuvinte</em>' % len(x.split()), E(x[:900] + ("…" if len(x) > 900 else "")), pid, "#" + a if a else "") for a, t, x in secs)
    fisa = ('<div class="card2"><input type="search" id="fq" placeholder="Caută în fișă…"><div id="fl">%s</div></div>' % fisa
            if secs else '<p class="muted">Fișa nu are secțiuni numerotate.</p>')

    # ---------------- verificări
    ver = ('<div class="cols"><div class="card2"><h3>%s Verificare în registre de firme</h3><p class="muted small">Căutări gata făcute în versiunile gratuite '
           'ale rusprofile.ru, list-org.com, infodebit.md și northdata.com. Se deschid în pagină nouă; rezultatele trebuie verificate (pot exista omonimi).</p>'
           '<ul class="plain">%s</ul></div><div class="card2"><h3>%s Surse oficiale citate în fișă</h3><div class="src">%s</div></div></div>'
           % (ic("search"), "".join(registre_rows), ic("book"),
              "".join('<a href="%s" rel="noopener" target="_blank">%s<span>%s</span><small>%s</small></a>'
                      % (E(u), ic("link"), E(re.sub(r"^https?://(www\.)?", "", u).split("/")[0]), E(u[:90]))
                      for u in surse) or '<p class="muted">—</p>'))

    tabs = [("prez", "Prezentare", ov), ("cron", "Cronologie (%d)" % len(toate), cron), ("retea", "Rețea (%d)" % len(rows), retea),
            ("presa", "Presă (%d)" % len(sub), presa), ("fisa", "Fișa (%d secțiuni)" % len(secs), fisa), ("ver", "Verificări", ver)]
    # file accesibile: cititoarele de ecran anunță fila deschisă; săgețile stânga/dreapta mută între file
    nav = "".join('<button class="tab%s" data-tab="%s" role="tab" id="t-%s" aria-controls="%s" aria-selected="%s" tabindex="%s">%s</button>'
                  % (" on" if k == "prez" else "", k, k, k, "true" if k == "prez" else "false", "0" if k == "prez" else "-1", E(t))
                  for k, t, _ in tabs)
    panes = "".join('<div class="pane%s" id="%s" role="tabpanel" aria-labelledby="t-%s" tabindex="0">%s</div>'
                    % (" on" if k == "prez" else "", k, k, body) for k, _, body in tabs)
    if org:
        head = head.replace('<div class="dos-code">DOSAR %s' % E(cod_dosar(c)), '<div class="dos-code">ORGANIZAȚIE %s' % E(str(c["n"])), 1)
    elif conex:
        head = head.replace('<div class="dos-code">DOSAR %s' % E(cod_dosar(c)), '<div class="dos-code">PERSOANĂ CONEXĂ %s' % E(str(c["n"])), 1)
    return ('<div class="dossier"><p class="small"><a href="%s">← %s</a></p>%s%s'
            '<div class="note">%s</div><div class="tabs" role="tablist">%s</div>%s</div>'
            '<script src="/js/cytoscape.min.js"></script><script>%s</script><script>%s</script><script>%s</script>'
            % ("/organizatii/" if org else ("/conexe/" if conex else "/"), "Organizații" if org else ("Persoane conexe" if conex else "Toate persoanele"), head, kpi, E(disclaimer), nav, panes, JS, ton.JS, CRON_JS))


# Butonul de ordine (crescător/descrescător) pentru toate cronologiile: profil (biografie, cronologie), fișe (secțiunile cu evenimente).
# Alegerea se păstrează în browser și se aplică peste tot; elementele fără dată rămân la sfârșit.
CRON_JS = r"""
(function(){function run(){
 var LS='cronOrd',ord=null;try{ord=localStorage.getItem(LS)}catch(e){}
 var L={asc:'↑ Cele mai vechi întâi',desc:'↓ Cele mai noi întâi'};
 var LUNI={ianuarie:1,februarie:2,martie:3,aprilie:4,mai:5,iunie:6,iulie:7,august:8,septembrie:9,octombrie:10,noiembrie:11,decembrie:12,'începutul':1,'inceputul':1,'primăvara':4,'primavara':4,vara:7,'toamna':10,'sfârșitul':12,'sfarsitul':12};
 function key(t){t=(t||'').replace(/\s+/g,' ').toLowerCase();var m=t.match(/(\d{1,2})\.(\d{1,2})\.(\d{4})/);if(m)return +m[3]*10000+m[2]*100+ +m[1];
  m=t.match(/(\d{1,2})\.(\d{4})/);if(m)return +m[2]*10000+m[1]*100+1;
  m=t.match(/([a-zăâîșțş]+)\s+(?:lui\s+)?(1[89]\d\d|20\d\d)/);if(m&&LUNI[m[1]])return +m[2]*10000+LUNI[m[1]]*100+1;
  m=t.match(/\b(1[89]\d\d|20\d\d)\b/);return m?+m[1]*10000+101:null}
 var groups=[];
 function add(items,head){if(items.length>1)groups.push({items:items,head:head})}
 Array.prototype.forEach.call(document.querySelectorAll('.tl'),function(tl){
  add(Array.prototype.filter.call(tl.children,function(c){return c.classList.contains('tl-i')}),function(){return tl});
 });
 Array.prototype.forEach.call(document.querySelectorAll('section.panel,section'),function(sec){
  var ev=Array.prototype.filter.call(sec.children,function(c){return c.classList.contains('event')});
  add(ev,function(){return ev[0]});
 });
 groups=groups.filter(function(g){return g.items.some(function(i){return key((i.querySelector('.tl-d,strong')||i).textContent)!==null})});
 var btns=[];
 groups.forEach(function(g){g.items.forEach(function(i,n){i.__o=n});
  // reper fix după ultimul element: sortarea nu mai inserează față de un element care se mută și el (cauza ordinii greșite, 18.12.2026)
  var last=g.items[g.items.length-1];g.end=document.createComment('cron-end');last.parentNode.insertBefore(g.end,last.nextSibling);
  var b=document.createElement('button');b.type='button';b.className='cron-ord';b.style.cssText='margin:6px 0 10px;padding:5px 12px;border:1px solid #c7d2fe;border-radius:999px;background:#eef2ff;color:#3730a3;font:600 12.5px system-ui,sans-serif;cursor:pointer';
  g.btn=b;btns.push(b);var h=g.head();
  h.parentNode.insertBefore(b,h);
  b.onclick=function(){ord=(ord==='asc')?'desc':(ord==='desc'?'asc':(g.cur==='asc'?'desc':'asc'));try{localStorage.setItem(LS,ord)}catch(e){}apply()}});
 function sortG(g,o){var it=g.items.slice();
  it.sort(function(a,b){var x=key((a.querySelector('.tl-d,strong')||a).textContent),y=key((b.querySelector('.tl-d,strong')||b).textContent);
   if(x===null&&y===null)return a.__o-b.__o;if(x===null)return 1;if(y===null)return -1;return (o==='asc'?x-y:y-x)||a.__o-b.__o});
  var par=g.items[0].parentNode;it.forEach(function(i){par.insertBefore(i,g.end)});g.cur=o;
  g.btn.textContent='Ordine: '+(o==='asc'?'crescător (vechi → nou)':'descrescător (nou → vechi)')+' · schimbă'}
 function apply(){groups.forEach(function(g){sortG(g,ord)})}
 groups.forEach(function(g){var f=key((g.items[0].querySelector('.tl-d,strong')||g.items[0]).textContent),l=key((g.items[g.items.length-1].querySelector('.tl-d,strong')||g.items[g.items.length-1]).textContent);
  g.cur=(f!==null&&l!==null&&f>l)?'desc':'asc';g.btn.textContent='Ordine: '+(g.cur==='asc'?'crescător (vechi → nou)':'descrescător (nou → vechi)')+' · schimbă'});
 if(ord)apply();
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',run);else run()})();
"""


JS = r"""
(function(){
var $=function(s,r){return (r||document).querySelector(s)},$$=function(s,r){return [].slice.call((r||document).querySelectorAll(s))};
var red=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
// contoare animate
$$('[data-count]').forEach(function(b){var n=+b.dataset.count;if(red||!n)return;var t0=null;b.textContent='0';
 function st(t){if(!t0)t0=t;var k=Math.min(1,(t-t0)/900);b.textContent=Math.round(n*(1-Math.pow(1-k,3)));if(k<1)requestAnimationFrame(st)}requestAnimationFrame(st)});
// file
var drawn=false;
function show(k){$$('.tab').forEach(function(b){var on=b.dataset.tab===k;b.classList.toggle('on',on);b.setAttribute('aria-selected',on?'true':'false');b.tabIndex=on?0:-1});$$('.pane').forEach(function(p){p.classList.toggle('on',p.id===k)});
 if(k==='retea'&&!drawn){drawn=true;graph()}}
$$('.tab').forEach(function(b){b.onclick=function(){show(b.dataset.tab)}});
$('[role=tablist]').addEventListener('keydown',function(e){var t=$$('.tab'),i=t.indexOf(document.activeElement);if(i<0)return;
 var j=e.key==='ArrowRight'?(i+1)%t.length:e.key==='ArrowLeft'?(i-1+t.length)%t.length:e.key==='Home'?0:e.key==='End'?t.length-1:-1;
 if(j<0)return;e.preventDefault();t[j].focus();show(t[j].dataset.tab)});
$$('[data-go]').forEach(function(b){b.onclick=function(){show(b.dataset.go);$('.tabs').scrollIntoView({behavior:red?'auto':'smooth'})}});
if(/^#(stiri|presa)$/.test(location.hash))show('presa');
if(location.hash==='#retea')show('retea');
// cronologie
var fy='',fs='';function cf(){$$('.pane .tl-i').forEach(function(i){i.style.display=(!fy||i.dataset.y===fy)&&(!fs||i.dataset.s===fs)?'':'none'})}
$$('.yr').forEach(function(b){b.onclick=function(){$$('.yr').forEach(function(x){x.classList.toggle('on',x===b)});fy=b.dataset.y;cf()}});
$$('.sr').forEach(function(b){b.onclick=function(){$$('.sr').forEach(function(x){x.classList.toggle('on',x===b)});fs=b.dataset.s;cf()}});
// filtre text
function norm(s){return (s||'').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g,'')}
function filt(inp,items,info){var q=$(inp);if(!q)return;q.oninput=function(){var v=norm(q.value),n=0;$$(items).forEach(function(i){var ok=!v||norm(i.textContent).indexOf(v)>=0;i.style.display=ok?'':'none';if(ok)n++});
 if(info&&$(info))$(info).textContent=v?n+' rezultate':$(info).dataset.d}}
if($('#nqi'))$('#nqi').dataset.d=$('#nqi').textContent;
filt('#nq','#nl>li','#nqi');filt('#cxq','.cx-r');filt('#fq','#fl>details');
// mini-graf
function graph(){var D=window.__MG;if(!D||!window.cytoscape)return;
 var dir={},tot=[0,0];D.e.forEach(function(e){dir[e.t]=e.d;tot[e.d?1:0]++});var cnt=[0,0];
 var els=D.n.map(function(n){var lv=10;if(!n.c){var k=dir[n.id]?1:0,big=tot[k]>14;lv=(k?6:2)+(big?(cnt[k]++%2)*2:0)}
  return {data:{id:n.id,label:n.l,col:D.col[n.t]||'#64748b',img:n.img||'',c:n.c||0,lv:lv}}})
  .concat(D.e.map(function(e,i){return {data:{id:'e'+i,source:e.s,target:e.t,r:e.r,d:e.d,ev:e.ev}}}));
 var cy=cytoscape({container:$('#mg'),elements:els,wheelSensitivity:.25,
  style:[{selector:'node',style:{'background-color':'#0f172a','border-width':3,'border-color':'data(col)','label':'data(label)','color':'#e2e8f0','font-size':11,
   'text-valign':'bottom','text-margin-y':5,'text-wrap':'wrap','text-max-width':110,'width':34,'height':34,'text-outline-color':'#0b1020','text-outline-width':2,'font-family':'Inter,system-ui,sans-serif'}},
   {selector:'node[img!=""]',style:{'background-image':'data(img)','background-fit':'cover','background-color':'#fff'}},
   {selector:'node[c=1]',style:{'width':74,'height':74,'border-width':4,'border-color':'#22d3ee','font-size':13,'font-weight':700,'underlay-color':'#22d3ee','underlay-opacity':.25,'underlay-padding':8}},
   {selector:'edge',style:{'width':1.6,'line-color':'#6366f1','opacity':.75,'curve-style':'bezier','target-arrow-shape':'triangle','target-arrow-color':'#6366f1','arrow-scale':.7}},
   {selector:'edge[d=0]',style:{'line-style':'dashed','line-color':'#64748b','target-arrow-color':'#64748b'}},
   {selector:'.hl',style:{'line-color':'#22d3ee','target-arrow-color':'#22d3ee','width':3,'opacity':1,'border-color':'#22d3ee'}},
   {selector:'.dim',style:{'opacity':.18}}],
  layout:{name:'concentric',concentric:function(n){return n.data('lv')},levelWidth:function(){return 1},minNodeSpacing:14,padding:10,animate:!red,animationDuration:700}});
 var info=$('#mg-info');
 function focus(n){cy.elements().addClass('dim').removeClass('hl');n.closedNeighborhood().removeClass('dim').addClass('hl')}
 cy.on('tap','node',function(e){var n=e.target;focus(n);var ed=n.connectedEdges()[0];
  info.innerHTML='<b>'+n.data('label')+'</b>'+(ed&&!n.data('c')?' — '+(ed.data('r')||'legătură')+(ed.data('d')?' (directă)':' (indirectă)')+(ed.data('ev')?'<br>„'+ed.data('ev')+'”':''):'')});
 cy.on('tap','edge',function(e){var ed=e.target;cy.elements().addClass('dim');ed.removeClass('dim').addClass('hl');ed.connectedNodes().removeClass('dim');
  info.innerHTML='<b>'+ed.target().data('label')+'</b> — '+(ed.data('r')||'legătură')+'<br>„'+(ed.data('ev')||'')+'”'});
 cy.on('tap',function(e){if(e.target===cy){cy.elements().removeClass('dim hl');info.textContent='Atinge un nod sau o linie pentru detalii.'}});
 cy.on('mouseover','node',function(e){$('#mg').style.cursor='pointer'});cy.on('mouseout','node',function(){$('#mg').style.cursor=''});
}
})();
"""

CSS = """
.dossier{--cy:#22d3ee}
.dos-head{position:relative;overflow:hidden;display:flex;gap:28px;align-items:flex-start;flex-wrap:wrap;padding:28px;border-radius:20px;color:#e2e8f0;
background:radial-gradient(600px 300px at 85% 0%,rgba(34,211,238,.18),transparent 60%),radial-gradient(500px 300px at 10% 110%,rgba(124,58,237,.35),transparent 60%),linear-gradient(135deg,#0b1020,#171847 60%,#1e1b4b);
box-shadow:0 30px 60px -30px rgba(15,23,42,.7);animation:fu .5s ease both}
.dos-grid{position:absolute;inset:0;background-image:linear-gradient(rgba(148,163,184,.07) 1px,transparent 1px),linear-gradient(90deg,rgba(148,163,184,.07) 1px,transparent 1px);background-size:28px 28px;mask-image:linear-gradient(180deg,#000,transparent);pointer-events:none}
.dos-por{position:relative;flex:none;border-radius:18px;padding:3px;background:linear-gradient(160deg,#22d3ee,#6366f1 50%,#a855f7);box-shadow:0 0 34px rgba(34,211,238,.35)}
.dos-por .av.big{width:170px;height:210px;border-radius:15px;display:block;box-shadow:none;background:#0f172a;color:#c7d2fe}
span.av.big{display:flex!important;align-items:center;justify-content:center;font-size:52px;letter-spacing:.04em}
.dos-scan{position:absolute;left:3px;right:3px;top:3px;height:36%;border-radius:15px 15px 0 0;background:linear-gradient(180deg,rgba(34,211,238,.28),transparent);animation:scan 3.6s ease-in-out infinite;pointer-events:none}
@keyframes scan{0%,100%{transform:translateY(0);opacity:.0}10%{opacity:.9}50%{transform:translateY(170%);opacity:.6}60%{opacity:0}}
.dos-id{position:relative;flex:1;min-width:260px}
.dos-code{font:600 12px/1 ui-monospace,Consolas,monospace;letter-spacing:.18em;color:#67e8f9;margin:4px 0 10px}
.dos-head h1{color:#fff;font-size:36px;font-weight:800;letter-spacing:-.025em;margin:0 0 12px;text-shadow:0 2px 24px rgba(99,102,241,.45)}
.dos-bdgs{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}
.bdg{display:inline-flex;align-items:center;gap:6px;padding:5px 12px;border-radius:999px;font-size:12.5px;font-weight:700;background:rgba(148,163,184,.16);color:#e2e8f0;border:1px solid rgba(148,163,184,.28)}
.bdg.red{background:rgba(244,63,94,.18);color:#fecdd3;border-color:rgba(244,63,94,.45)}
.bdg.amber{background:rgba(245,158,11,.16);color:#fde68a;border-color:rgba(245,158,11,.4)}
.bdg .ic.s{width:14px;height:14px}
.pulse{width:8px;height:8px;border-radius:50%;background:#f59e0b;box-shadow:0 0 0 0 rgba(245,158,11,.7);animation:pl 1.8s infinite}
@keyframes pl{70%{box-shadow:0 0 0 9px rgba(245,158,11,0)}100%{box-shadow:0 0 0 0 rgba(245,158,11,0)}}
.dos-lead{color:#cbd5e1;font-size:15px;line-height:1.6;max-width:820px;margin:0 0 16px}
.dos-act{display:flex;flex-wrap:wrap;gap:8px}.dos-act .btn{margin:0;display:inline-flex;align-items:center;gap:8px;border:0;cursor:pointer;font:600 14px var(--font)}
.btn.ghost{background:rgba(255,255,255,.08);color:#e0e7ff;box-shadow:inset 0 0 0 1px rgba(165,180,252,.35)}.btn.ghost:hover{background:rgba(255,255,255,.14)}
.ic{width:18px;height:18px;flex:none}
.dossier .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:16px 0}
.dossier .kpi{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:14px 16px;position:relative;overflow:hidden;box-shadow:var(--shadow);animation:fu .5s ease both}
.dossier .kpi:nth-child(2){animation-delay:.05s}.dossier .kpi:nth-child(3){animation-delay:.1s}.dossier .kpi:nth-child(4){animation-delay:.15s}.dossier .kpi:nth-child(5){animation-delay:.2s}.dossier .kpi:nth-child(6){animation-delay:.25s}
.dossier .kpi::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:linear-gradient(180deg,var(--brand),var(--cyan))}
.dossier .kpi span{display:flex;align-items:center;gap:6px;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600}
.dossier .kpi span .ic{width:15px;height:15px;color:var(--brand)}
.dossier .kpi b{display:block;font-size:26px;font-weight:800;margin-top:6px;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.tabs{position:sticky;top:0;z-index:5;display:flex;gap:4px;overflow:auto;margin:20px 0 14px;padding:6px;background:rgba(255,255,255,.85);backdrop-filter:blur(8px);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow)}
.tab{flex:none;border:0;background:none;padding:9px 14px;border-radius:10px;font:600 14px var(--font);color:var(--ink2);cursor:pointer;transition:background .15s,color .15s}
.tab:hover{background:#eef2ff}.tab.on{background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff;box-shadow:0 8px 18px -10px rgba(79,70,229,.8)}
.pane{display:none}.pane.on{display:block;animation:fu .35s ease both}
@keyframes fu{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.cols{display:grid;grid-template-columns:1.3fr 1fr;gap:16px;align-items:start}.cols.net{grid-template-columns:1.5fr 1fr}
.card2{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:18px;box-shadow:var(--shadow);margin-bottom:16px;transition:box-shadow .2s,border-color .2s}
.card2:hover{border-color:#c7d2fe;box-shadow:0 1px 2px rgba(15,23,42,.05),0 16px 34px -18px rgba(79,70,229,.45)}
.card2 h3{display:flex;align-items:center;gap:8px;margin:0 0 14px;font-size:15px}.card2 h3 .ic{color:var(--brand)}
.fcs{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:10px}
.fc small.rol{font-weight:400;color:#64748b;font-size:13px}a.in-link{color:#4338ca;text-decoration:underline;text-underline-offset:2px}a.in-link:hover{color:#6d28d9}.dos-lead a.in-link{color:#c7d2fe}.dos-lead a.in-link:hover{color:#fff}
.fc{display:flex;gap:10px;align-items:flex-start;padding:12px;border-radius:12px;background:#f8faff;border:1px solid var(--line2);transition:transform .15s,border-color .15s}
.fc:hover{transform:translateY(-2px);border-color:#c7d2fe}.fc.wide{grid-column:1/-1}
.fc>.ic{color:#fff;background:linear-gradient(135deg,var(--brand),var(--cyan));padding:6px;width:30px;height:30px;border-radius:9px}
.fc span{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:600}.fc b{font-size:14px;font-weight:600}
.var{display:inline-block;font-style:normal;background:#eef2ff;color:#3730a3;border-radius:8px;padding:2px 8px;margin:3px 4px 0 0;font-weight:600;font-size:13px}
.bars{display:flex;align-items:flex-end;gap:6px;height:150px;padding-top:6px}
.bar{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;gap:4px}
.bar i{display:block;width:100%;max-width:26px;height:var(--h);min-height:3px;border-radius:6px 6px 2px 2px;background:linear-gradient(180deg,var(--cyan),var(--brand));transform-origin:bottom;animation:gr .8s cubic-bezier(.2,.8,.2,1) both}
.bar:hover i{filter:brightness(1.15);box-shadow:0 0 14px rgba(34,211,238,.6)}.bar small{font-size:10px;color:var(--muted)}
@keyframes gr{from{transform:scaleY(0)}to{transform:scaleY(1)}}
.mini-ev{padding:9px 0;border-top:1px solid var(--line2);font-size:14px}.mini-ev b{color:var(--brand);margin-right:6px;font-variant-numeric:tabular-nums}
.lnk{background:none;border:0;padding:0;margin-top:10px;display:inline-block;color:var(--brand);font:600 13.5px var(--font);cursor:pointer}
.flt{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:14px}.flt input{flex:1;min-width:220px}
.yr{border:1px solid #e0e7ff;background:#eef2ff;color:#3730a3;border-radius:999px;padding:5px 12px;font:600 12.5px var(--font);cursor:pointer}
.sr{border:1px solid #cffafe;background:#ecfeff;color:#155e75;border-radius:999px;padding:5px 12px;font:600 12.5px var(--font);cursor:pointer}.sr.on{background:#0e7490;color:#fff;border-color:transparent}.flt-sep{width:1px;height:22px;background:var(--line);margin:0 4px}
.chip.src-f{background:#eef2ff;color:#3730a3}.chip.src-p{background:#ecfeff;color:#155e75}.chip.src-p.tg{background:#fef3c7;color:#92400e}.tl-d .chip{font-size:10.5px;padding:1px 7px;margin-left:6px;vertical-align:1px;letter-spacing:0}.mini-ev .chip{font-size:10.5px;padding:1px 7px;margin:0 6px 0 0}.mini-ev .tr-dot,.tl-b .tr-dot{margin-right:6px}
.yr.on{background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff;border-color:transparent}
.tl{position:relative;padding-left:22px}
.ct table{width:100%;border-collapse:collapse;font-size:14px}.ct th{text-align:left;font:600 12px var(--font);color:var(--muted);padding:6px 8px;border-bottom:1px solid var(--line2)}.ct td{padding:8px;border-top:1px solid var(--line2);vertical-align:top}.ct .table-wrap{overflow-x:auto}.ct td a{word-break:break-all}
.bio .tl-i{display:block!important}.bio .tl-i::before{border-color:#0891b2}.chip.acz{background:#fde2e2;color:#9f1239;font-weight:700}.chip.acz.cd{background:#7f1d1d;color:#fff}.bio-src{font-size:12.5px;margin-top:3px;color:var(--muted)}.tl::before{content:"";position:absolute;left:6px;top:4px;bottom:4px;width:2px;background:linear-gradient(180deg,var(--cyan),var(--brand2))}
.tl-i{position:relative;padding:0 0 18px}.tl-i::before{content:"";position:absolute;left:-21px;top:5px;width:12px;height:12px;border-radius:50%;background:#fff;border:3px solid var(--brand);box-shadow:0 0 0 4px rgba(79,70,229,.12)}
.tl-d{font:700 12.5px var(--font);color:var(--brand);letter-spacing:.04em}.tl-b{font-size:14px;margin-top:2px}.tl-b .chip{font-size:11px;padding:2px 8px}
.card2.dark{background:radial-gradient(500px 300px at 50% 40%,#1e1b4b,#0b1020);border-color:#1e293b;color:#cbd5e1}
#mg{height:540px;border-radius:12px}.card2.dark #mg-info{color:#cbd5e1;margin-top:8px;min-height:40px;font-size:13px}.card2.dark #mg-info b{color:#fff}
.mg-leg{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:12px;color:#94a3b8;margin-top:8px}.mg-leg i{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px;vertical-align:-1px}
.cx-list{max-height:420px;overflow:auto;margin:10px 0}
.cx-r{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;padding:9px 6px;border-bottom:1px solid var(--line2);border-radius:8px}.cx-r:hover{background:#f5f7ff}
.cx-r>i{width:10px;height:10px;border-radius:50%;flex:none}.cx-r .chip{margin:0}
.acc{border:1px solid var(--line);border-radius:12px;margin:8px 0;background:#fff;overflow:hidden;transition:border-color .15s}
.acc[open]{border-color:#c7d2fe;box-shadow:0 10px 24px -18px rgba(79,70,229,.6)}
.acc summary{cursor:pointer;list-style:none;display:flex;justify-content:space-between;gap:10px;padding:12px 14px;font-weight:600}
.acc summary::-webkit-details-marker{display:none}.acc summary::after{content:"+";color:var(--brand);font-weight:800}.acc[open] summary::after{content:"–"}
.acc summary em{margin-left:auto;font-style:normal;font-size:12px;color:var(--muted);font-weight:500}
.acc p{margin:0;padding:0 14px;color:var(--ink2);font-size:14px}.acc .lnk{margin:8px 14px 14px}
#fq,#cxq{width:100%}
.src{display:grid;gap:8px}.src a{display:grid;grid-template-columns:auto 1fr;gap:2px 10px;padding:10px 12px;border-radius:12px;background:#f8faff;border:1px solid var(--line2)}
.src a .ic{grid-row:span 2;color:var(--brand);margin-top:2px}.src a span{font-weight:700;color:var(--ink)}.src a small{color:var(--muted);word-break:break-all}
.src a:hover{text-decoration:none;border-color:#c7d2fe}
.dossier .note{margin:0 0 4px}
@media (max-width:900px){.cols,.cols.net{grid-template-columns:1fr}.dos-head{padding:20px;gap:18px}.dos-por .av.big{width:120px;height:150px}.dos-head h1{font-size:27px}#mg{height:360px}}
@media (prefers-reduced-motion:reduce){.dossier *{animation:none!important;transition:none!important}}
"""
