"""Sincronizează paginile statice din registru (raport, distribuție) cu datele curente.

Paginile din site/continut/pagini/ au fost extrase o singură dată din registrul de la 27.11.2026 (31 de fișe).
Aici numerele, graficul de distribuție și cronologia se recalculează la fiecare build din meta.json, biografii.json
și indexul surselor, ca să rămână la zi când apar fișe noi."""
import html
import re
from collections import Counter, OrderedDict

LUNI = ["Ian", "Feb", "Mar", "Apr", "Mai", "Iun", "Iul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# categoriile cu culoare fixă; restul primesc culori din paletă
CULORI = OrderedDict([("Documente internaționale", "#28577e"), ("Actualizare UE", "#6a95c4"),
                      ("Verificări factuale", "#e0a33c"), ("Măsură administrativă", "#c8553d"),
                      ("Alte cazuri din registru", "#9aa9b8")])
PALETA = ["#3f8f6b", "#7b5ea7", "#d17b9c", "#2e9aa6", "#a3a33a", "#b5651d", "#4b6cb7", "#8c564b", "#5aa469", "#c2524f"]


def _pct(n, t):
    return "%.1f" % (100.0 * n / t)


def distributie(doc, catalog):
    """Reface graficul și textele cu numere din pagina „Distribuție”."""
    t = len(catalog)
    cnt = Counter(x.get("categorie") or "Alte cazuri din registru" for x in catalog)
    ordine = [k for k in CULORI if k in cnt] + sorted((k for k in cnt if k not in CULORI), key=lambda k: -cnt[k])
    culori = dict(CULORI)
    for i, k in enumerate(k for k in ordine if k not in CULORI):
        culori[k] = PALETA[i % len(PALETA)]
    circ = 2 * 3.141592653589793 * 80
    off, cercuri = 0.0, ""
    for k in ordine:
        n = cnt[k]
        l = circ * n / t
        cercuri += ('<circle cx="110" cy="110" fill="none" r="80" stroke="%s" stroke-dasharray="%.2f %.2f" stroke-dashoffset="-%.2f" '
                    'stroke-width="38" transform="rotate(-90 110 110)"><title>%s: %d (%s%%)</title></circle>'
                    % (culori[k], l, circ - l, off, html.escape(k), n, _pct(n, t)))
        off += l
    leg = "".join('<li><span class="sw" style="background:%s"></span>%s — <b>%d</b> (%s%%)</li>' % (culori[k], html.escape(k), cnt[k], _pct(cnt[k], t)) for k in ordine)
    svg = ('<svg aria-label="Distribuție pe categorie, n=%d" height="220" role="img" viewbox="0 0 220 220" width="220">%s'
           '<text fill="#1d2b3a" font-size="26" font-weight="700" text-anchor="middle" x="110" y="106">%d</text>'
           '<text fill="#5a6b7d" font-size="12" text-anchor="middle" x="110" y="126">fișe</text></svg><ul class="leg">%s</ul>' % (t, cercuri, t, leg))
    doc = re.sub(r'<svg aria-label="Distribuție pe categorie.*?</ul>', lambda m: svg, doc, count=1, flags=re.S)
    doc = re.sub(r"Distribuție — \d+ de fișe", "Distribuție — %d de fișe" % t, doc)
    doc = re.sub(r"categoria principală \(n=\d+\)", "categoria principală (n=%d)" % t, doc)
    rez = cnt.get("Alte cazuri din registru", 0)
    ue = cnt.get("Actualizare UE", 0)
    doc = doc.replace("Fișele 07 și 29 și registrul nominal consemnează", "Fișa 07 și registrul nominal consemnează")
    doc = re.sub(r"Categoria reziduală are \d+ fișe", "Categoria reziduală are %d fișe" % rez, doc)
    doc = re.sub(r"Nu putem spune că cele \d+ persoane sunt mai puțin implicate și nici că cele \d+ din",
                 "Nu putem spune că cele %d persoane sunt mai puțin implicate și nici că cele %d din" % (rez, ue), doc)
    noi = [k for k in ordine if k not in CULORI]
    if noi:
        nota = ('<p class="note">Din fișa 32 încolo (desemnări din alte regimuri: Ucraina, SUA, Transnistria) fiecare fișă are categoria '
                'regimului pe baza căruia a fost adăugată; nu sunt grupate în „Alte cazuri din registru”. Numărul total de fișe: %d.</p>' % t)
        doc = doc.replace('<div class="pie">', nota + '<div class="pie">', 1)
    return doc


def _datele_2026(bio):
    rez = {}
    for e in bio or []:
        m = re.match(r"(\d\d)\.(\d\d)\.2026$", (e.get("data") or "").strip())
        if m:
            rez.setdefault(int(m.group(2)), set()).add(m.group(1) + "." + m.group(2))
    return rez


def raport(doc, catalog, bio, n_surse, link, azi=""):
    """Actualizează KPI-urile, cronologia și notele din raport."""
    t = len(catalog)
    doc = re.sub(r"<strong>\d+</strong>(Persoane în registrul de bază)", r"<strong>%d</strong>\1" % t, doc)
    doc = re.sub(r"<strong>\d+</strong>Fișe individuale \(01–\d+\)", "<strong>%d</strong>Fișe individuale (01–%02d)" % (t, t), doc)
    if n_surse:
        doc = re.sub(r"<strong>\d+</strong>(Surse URL distincte)", r"<strong>%d</strong>\1" % n_surse, doc)
    existente = set(re.findall(r'<td>(\d\d) · <a class="portal-link"', doc.split('id="cronologie"', 1)[-1].split('id="matrice"', 1)[0]))
    rows = ""
    for x in catalog:
        d = _datele_2026(bio.get(x["id"]))
        if "%02d" % x["n"] in existente:
            continue
        cells, tot = "", 0
        for mth in range(1, 12):
            zile = sorted(d.get(mth, []))
            tot += len(zile)
            cells += ('<td title="%s"><span class="dot">●</span>%d</td>' % (", ".join(zile), len(zile))) if zile else "<td>—</td>"
        rows += '<tr><td>%02d · <a class="portal-link" href="%s">%s</a></td>%s<td>%d</td></tr>' % (x["n"], link(x["id"]), html.escape(x["nume"]), cells, tot)
    if rows:
        doc = doc.replace("</tbody></table></div><small>Fiecare marcaj", rows + "</tbody></table></div><small>Fiecare marcaj", 1)
    doc = doc.replace("Sunt incluse toate cele 31 de fișe. Data ediției (27.11.2026) este exclusă.",
                      "Sunt incluse toate cele %d fișe; datele din decembrie 2026 nu apar în tabel (coloanele merg până în noiembrie)." % t)
    doc = doc.replace("Toate cele 31 de fișe sunt incluse. Categoriile",
                      "Matricea acoperă fișele 01–31 din ediția 27.11.2026; fișele de la 32 încolo sunt desemnări din alte regimuri și nu au fost clasificate pe aceste tipuri. Categoriile")
    if azi:
        doc = re.sub(r"01\.01–\d\d\.\d\d\.2026 • Registru", "01.01–%s • Registru" % azi, doc)
    return doc
