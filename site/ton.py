"""Tonul știrilor (negativ / neutru / pozitiv) față de persoana menționată și trendul lor în timp.

Clasificare euristică, fără cost: cuvinte-cheie în română și rusă din titlu (și din titlurile celorlalte
publicații care scriu despre același subiect).
  negativ = știre defavorabilă persoanei (sancțiuni, acuzații, dosare, rețineri, scheme, condamnări…)
  pozitiv = știre favorabilă (achitare, ridicarea sancțiunilor, eliberare, clasarea dosarului, felicitări…)
  neutru  = restul (declarații, interviuri, mențiuni fără judecată).
Ordinea în care se decide tonul unui subiect:
  1. corectarea ta (site/continut/ton_manual.json, trimisă din pagina „Trend știri” cu butoanele de lângă fiecare știre);
  2. Claude Haiku, care a citit titlul având ca exemple corectările tale (site/continut/ton_ai.json, scris de site/ton_invata.py);
  3. cuvintele-cheie de mai jos, plus expresiile învățate din corectările tale (site/continut/ton_invatat.json).
Postările din canalele Telegram ale persoanei însăși nu intră în trend (nu arată cum e vizată de alții).
"""
import datetime as dt
import html
import json
import os
import re
import unicodedata

E = html.escape

# Fragmente de cuvânt: se potrivesc de la începutul unui cuvânt; „$” la final = cuvânt întreg.
NEG = """
sanctiun sanctionat acuz inculp invinuit banuit suspect dosar\\w*\\s+penal urmarir\\w*\\s+penal cauza\\s+penala retinut retiner
arest condamnat condamnar dosar\\w*$ avere\\w*\\s+nejustificat nejustificat retras\\w*\\s+cetatenia
retrager\\w*\\s+(a\\s+)?cetateni fara\\s+cetatenia inchisoare detentie puscarie perchezit frauda$ fraude fraudul coruptie corupt mita$ mituir mituit
spalare spalarea finantare\\w*\\s+ilegal finantar\\w*\\s+ocult cumpar\\w*\\s+(de\\s+)?vot coruper\\w*\\s+alegator schema$ scheme schemel
ilegal contraband evaziune delapid escroc trafic\\w*\\s+de\\s+influent tradare tradator fugar fugit$ in\\s+cautare dat\\w*\\s+in\\s+urmarire
mandat\\w*\\s+de\\s+arest extrad confiscat confiscar sechestr interdicti interzis expulz persona\\s+non\\s+grata amenda$ amenzi amendat
scandal propaganda dezinformar destabiliz ingerint subminar furt$ furturi$ jefuit prejudic delict infractiun ancheta anchetat trimis\\w*\\s+(\\w+\\s+)?in\\s+judecata
mizerie manipul santaj
санкц обвин подозрева задерж арест осужд осуди приговор лишени\\w*\\s+свобод тюрьм колони\\w*\\s+обыск мошенн коррупц взятк подкуп
по\\s+делу дело\\s+о лиши\\w*\\s+гражданств отмыв незаконн нелегальн схем контрабанд хищен растрат розыск беглы бежал экстрадиц конфиск запрет выдвор штраф скандал
заключени передач\\w*\\s+в\\s+суд пропаганд дезинформ дестабилиз уголовн преступ расследова фальсифик шантаж
"""
POZ_TARE = """
achitat achitar ridicar\\w*\\s+sanctiun ridicat\\w*\\s+sanctiun scos\\w*\\s+de\\s+pe\\s+list exclus\\w*\\s+de\\s+pe\\s+list
elimina\\w*\\s+de\\s+pe\\s+list anular\\w*\\s+sanctiun anulat\\w*\\s+sanctiun (a\\s+fost|au\\s+fost)\\s+(eliberat|anulat)\\w*
eliberat\\w*\\s+din\\s+(arest|detenti|inchisoare|custodie) clasat clasar
incetar\\w*\\s+urmarir incetat\\w*\\s+urmarir reabilitat victorie\\s+in\\s+instanta castigat\\w*\\s+(procesul|la\\s+cedo|in\\s+instanta)
оправда снят\\w*\\s+санкц сняли\\s+санкц исключ\\w*\\s+из\\s+(санкц|списк) отмен\\w*\\s+санкц (был\\w*|были)\\s+освобожд освобожд\\w*\\s+из\\s+(под|сизо|тюрьм|заключ)
прекращ\\w*\\s+уголовн выиграл\\w*\\s+(суд|дело|процесс)
"""
POZ = """
felicit apreciat laudat castigat$ a\\s+castigat in\\s+favoarea nevinovat
поздрав победил в\\s+пользу невинов
"""


def _norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower().replace("ё", "е").replace("й", "и"))
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _rx(words):
    parts = []
    for w in words.split():
        w = _norm(w)
        parts.append(r"(?<!\w)" + (w[:-1] + r"(?!\w)" if w.endswith("$") else w))
    return re.compile("|".join(parts))


R_NEG, R_POZ_TARE, R_POZ = _rx(NEG), _rx(POZ_TARE), _rx(POZ)
ETICHETA = {"neg": "negativ", "neu": "neutru", "poz": "pozitiv"}
DIN_ETICHETA = {v: k for k, v in ETICHETA.items()}
MANUAL = {}   # link -> ton, corectările tale
AI = {}       # link -> ton, după Claude Haiku (cu corectările tale ca exemple)
INVATAT = {}  # ton -> [expresii normalizate] învățate din corectările tale
INCREDERE = {}  # link -> încrederea lui Claude (0–1)
ETICHETE = {"subiecte": [], "narative": []}  # listele din site/continut/etichete.json
ET_MANUAL = {}  # link -> {"subiecte": […], "narative": […]} puse de tine
ET_AI = {}      # link -> {"subiecte": […], "narative": […]} propuse de Claude


def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def ton_din(v):
    """„negativ” / {"ton": "negativ", …} / „neg” -> „neg”."""
    if isinstance(v, dict):
        v = v.get("ton", "")
    v = str(v or "").strip().lower()
    return v if v in ETICHETA else DIN_ETICHETA.get(v)


def incarca_manual(cont_dir):
    """Corectările tale, rezultatele lui Claude și expresiile învățate (fișierele lipsă = nimic)."""
    global MANUAL, AI, INVATAT, INCREDERE, ETICHETE, ET_MANUAL, ET_AI
    MANUAL = {k: t for k, t in ((k, ton_din(v)) for k, v in _json(os.path.join(cont_dir, "ton_manual.json")).items()
                                 if not k.startswith("_")) if t}
    ai = {k: v for k, v in _json(os.path.join(cont_dir, "ton_ai.json")).items() if not k.startswith("_")}
    AI = {k: t for k, t in ((k, ton_din(v)) for k, v in ai.items()) if t}
    INCREDERE = {k: float(v.get("incredere", 0.5)) for k, v in ai.items() if isinstance(v, dict)}
    et = _json(os.path.join(cont_dir, "etichete.json"))
    ETICHETE = {k: [str(e) for e in (et.get(k) or [])] for k in ("subiecte", "narative")}
    man = {k: v for k, v in _json(os.path.join(cont_dir, "ton_manual.json")).items() if not k.startswith("_")}
    ET_MANUAL = {k: _et(v) for k, v in man.items() if isinstance(v, dict) and ("subiecte" in v or "narative" in v)}
    ET_AI = {k: _et(v) for k, v in ai.items() if isinstance(v, dict) and ("subiecte" in v or "narative" in v)}
    # expresiile învățate (înainte aceste rânduri erau, din greșeală, după un „return” și nu se încărcau deloc)
    inv = _json(os.path.join(cont_dir, "ton_invatat.json"))
    INVATAT = {t: [_norm(e.get("expresie", "") if isinstance(e, dict) else e) for e in (inv.get(t) or [])]
               for t in ("neg", "neu", "poz")}


def _et(v):
    return {k: [str(e) for e in (v.get(k) or []) if isinstance(e, str)] for k in ("subiecte", "narative")}


def etichete(x):
    """(subiecte, narative, sursa): „m” = puse de tine, „a” = propuse de Claude, "" = niciuna."""
    grup = [x] + list(x.get("_alte") or [])
    for d, src in ((ET_MANUAL, "m"), (ET_AI, "a")):
        for y in grup:
            if y.get("link") in d:
                e = d[y["link"]]
                return e["subiecte"], e["narative"], src
    return [], [], ""


def _invatate(t):
    """Expresiile învățate găsite în textul normalizat, pe ton."""
    out = {}
    for k, lista in INVATAT.items():
        g = [e for e in lista if e and re.search(r"(?<!\w)" + re.escape(e) + r"(?!\w)", t)]
        if g:
            out[k] = g
    return out


def clasifica(text, invatat=True):
    """Întoarce (ton, cuvintele găsite). invatat=False = doar cuvintele-cheie de bază (pentru învățare)."""
    t = _norm(re.sub(r"\s+", " ", text or ""))
    tare = [m.group(0) for m in R_POZ_TARE.finditer(t)]  # cântăresc dublu (ex. „anularea sancțiunilor” conține și „sancțiuni”)
    neg = [m.group(0) for m in R_NEG.finditer(t)]
    poz = [m.group(0) for m in R_POZ.finditer(t)]
    inv = _invatate(t) if invatat else {}
    neg += ["învățat: " + e for e in inv.get("neg", [])] * 2  # o expresie învățată cântărește cât două cuvinte-cheie
    poz += ["învățat: " + e for e in inv.get("poz", [])] * 2
    sn, sp = len(neg), len(poz) + 2 * len(tare)
    if inv.get("neu"):  # expresie pe care ai corectat-o la neutru: anulează câte două cuvinte-cheie din fiecare parte
        k = 2 * len(inv["neu"])
        sn, sp = max(0, sn - k), max(0, sp - k)
        if sn == sp:
            return "neu", ["învățat: " + e for e in inv["neu"]] + neg + poz
    if sn > sp:
        return "neg", neg
    if sp > sn:
        return "poz", tare + poz
    return "neu", neg + tare + poz


def ton_det(x):
    """(ton, cuvinte, sursa deciziei): „m” = corectat de tine, „a” = Claude cu exemplele tale, „k” = cuvinte-cheie.
    Se uită la toate articolele subiectului (aceeași știre în mai multe publicații)."""
    grup = [x] + list(x.get("_alte") or [])
    for y in grup:
        if y.get("link") in MANUAL:
            return MANUAL[y["link"]], ["corectat de tine"], "m"
    for y in grup:
        if y.get("link") in AI:
            return AI[y["link"]], ["unitatea de analiză, după exemplele tale"], "a"
    texte = [x.get("titlu", "")] + [y.get("titlu", "") for y in (x.get("_alte") or [])]
    t, cuv = clasifica(" . ".join(texte))
    return t, cuv, "k"


def incredere(x):
    """Cât de sigură e alegerea tonului (0–1): corectarea ta = 1; Claude = încrederea lui;
    cuvinte-cheie = 0.6 dacă au găsit ceva clar, 0.35 dacă nu au găsit nimic sau găsesc în ambele sensuri."""
    t, cuv, src = ton_det(x)
    if src == "m":
        return 1.0
    if src == "a":
        for y in [x] + list(x.get("_alte") or []):
            if y.get("link") in AI:
                return INCREDERE.get(y["link"], 0.5)
    return 0.6 if (cuv and t != "neu") else 0.35


def ton(x):
    """Tonul unui subiect: corectarea ta, altfel Claude, altfel cuvintele-cheie (vezi ton_det)."""
    t, cuv, _ = ton_det(x)
    return t, cuv


def propriu(x, nume):
    """Postare din canalul Telegram al persoanei însăși („Telegram · Nume Prenume”)."""
    pub = _norm(x.get("publicatie", ""))
    return pub.startswith("telegram") and _norm(nume) in pub


def puncte(subiecte, nume):
    """[(data, ton)] pentru trend, fără postările proprii ale persoanei."""
    return [(x.get("data", "")[:10], ton(x)[0]) for x in subiecte if x.get("data") and not propriu(x, nume)]


def saptamani(azi, n=12):
    """Lunile primelor zile ale ultimelor n săptămâni (luni–duminică), de la cea mai veche."""
    d = azi.date() if isinstance(azi, dt.datetime) else azi
    start = d - dt.timedelta(days=d.weekday())
    return [start - dt.timedelta(weeks=k) for k in range(n - 1, -1, -1)]


def pe_saptamani(pts, azi, n=12):
    sap = saptamani(azi, n)
    out = [{"s": s, "neg": 0, "neu": 0, "poz": 0} for s in sap]
    for d, t in pts:
        try:
            z = dt.date.fromisoformat(d)
        except ValueError:
            continue
        k = (z - sap[0]).days // 7
        if 0 <= k < n:
            out[k][t] += 1
    return out


def _dm(d):
    return d.strftime("%d.%m")


COL = {"neg": "#d63c3d", "neu": "#b8bfca", "poz": "#2370cd"}
NUME = {"neg": "negative", "neu": "neutre", "poz": "pozitive"}


def grafic(sapt, h=150):
    """Coloane stivuite pe săptămâni (negative jos, apoi neutre, pozitive sus), cu sugestie la atingere."""
    mx = max([w["neg"] + w["neu"] + w["poz"] for w in sapt] + [1])
    cols = []
    for w in sapt:
        tot = w["neg"] + w["neu"] + w["poz"]
        segs = "".join('<i class="tr-%s" style="height:%.1f%%"></i>' % (k, 100.0 * w[k] / mx) for k in ("poz", "neu", "neg") if w[k])
        fin = w["s"] + dt.timedelta(days=6)
        tip = "%s–%s: %d subiecte · %d negative · %d neutre · %d pozitive" % (_dm(w["s"]), _dm(fin), tot, w["neg"], w["neu"], w["poz"])
        cols.append('<div class="tr-c" title="%s" tabindex="0" aria-label="%s"><div class="tr-st">%s</div><small>%s</small></div>'
                    % (E(tip), E(tip), segs, _dm(w["s"])))
    leg = "".join('<span><i class="tr-%s"></i>%s</span>' % (k, NUME[k]) for k in ("neg", "neu", "poz"))
    return ('<div class="tr-leg">%s</div><div class="tr-ch" style="height:%dpx">%s</div>' % (leg, h, "".join(cols)))


def rezumat(pts, azi, zile=30):
    lim = ((azi.date() if isinstance(azi, dt.datetime) else azi) - dt.timedelta(days=zile)).isoformat()
    c = {"neg": 0, "neu": 0, "poz": 0}
    for d, t in pts:
        if d >= lim:
            c[t] += 1
    return c


def indice(c):
    """De la -100 (toate negative) la +100 (toate pozitive)."""
    tot = sum(c.values())
    return round(100.0 * (c["poz"] - c["neg"]) / tot) if tot else 0


CSS = """
.tr-leg{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--ink2);margin-bottom:8px}
.tr-leg i,.tr-k i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.tr-ch{display:flex;align-items:flex-end;gap:5px;border-bottom:1px solid var(--line);padding-top:4px}
.tr-c{flex:1;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;outline:none}
.tr-st{width:100%;max-width:26px;height:100%;display:flex;flex-direction:column;justify-content:flex-end;gap:2px}
.tr-st i{display:block;width:100%;min-height:3px}.tr-st i:first-child{border-radius:4px 4px 0 0}
.tr-c small{font-size:10px;color:var(--muted);margin-top:4px;white-space:nowrap;transform:translateY(100%);position:relative;top:-2px}
.tr-c:hover .tr-st,.tr-c:focus .tr-st{filter:brightness(1.1);box-shadow:0 0 0 2px #c7d2fe;border-radius:4px}
.tr-ch{margin-bottom:22px}
i.tr-neg{background:#d63c3d}i.tr-neu{background:#b8bfca}i.tr-poz{background:#2370cd}
.tr-dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px;vertical-align:1px}
.tr-dot.neg{background:#d63c3d}.tr-dot.neu{background:#b8bfca}.tr-dot.poz{background:#2370cd}
.tr-k{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:13.5px;margin:10px 0 2px}.tr-k b{font-variant-numeric:tabular-nums}
.tr-tip{position:fixed;z-index:50;pointer-events:none;background:#0f172a;color:#fff;font-size:12.5px;padding:7px 10px;border-radius:8px;max-width:260px;box-shadow:0 8px 20px -8px rgba(15,23,42,.6)}
/* pagina comparativă */
.tr-per{display:flex;flex-wrap:wrap;gap:6px;margin:14px 0}
.tr-wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow)}
table.tr-t{width:100%;border-collapse:collapse;font-size:14px}
.tr-t th{text-align:left;font:600 11.5px var(--font);text-transform:uppercase;letter-spacing:.05em;color:var(--muted);padding:10px 10px;border-bottom:1px solid var(--line);white-space:nowrap;background:#f8fafc}
.tr-t td{padding:8px 10px;border-top:1px solid var(--line2);vertical-align:middle}
.tr-t td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.tr-t tr:hover td{background:#f5f7ff}.tr-t a{white-space:nowrap}
.tr-bar{display:flex;gap:2px;height:12px;min-width:120px}.tr-bar i{display:block;height:100%}.tr-bar i:first-child{border-radius:3px 0 0 3px}.tr-bar i:last-child{border-radius:0 3px 3px 0}
.tr-hm td.c{width:34px;min-width:34px;height:26px;padding:0;text-align:center;font-size:11.5px;font-variant-numeric:tabular-nums;border:2px solid #fff;border-radius:6px}
.tr-hm th.c{font-size:10px;text-transform:none;letter-spacing:0;padding:8px 2px;text-align:center}
@media (max-width:560px){.tr-t:not(.tr-hm) th:nth-child(3),.tr-t:not(.tr-hm) td:nth-child(3){display:none}.tr-t td,.tr-t th{padding:8px 6px}}
/* știrile pe ton, reclasificare, de antrenat */
button.tr-nb{font:inherit;font-weight:inherit;background:none;border:0;border-bottom:1px dashed currentColor;padding:0 1px;cursor:pointer;color:inherit}
button.tr-nb:hover{color:var(--brand,#4f46e5)}button.tr-nb.neg{color:#b42324}button.tr-nb.poz{color:#1b5fb4}
button.tr-barb{border:0;background:none;padding:0;cursor:pointer;width:100%}
.tr-t tr.sel td{background:#eef2ff}
.tr-det{background:var(--card);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow);padding:14px 16px;margin:16px 0;scroll-margin-top:70px}
.tr-dh{display:flex;align-items:baseline;gap:8px}.tr-dh b{font-size:16px}
.tr-x{margin-left:auto;font-size:22px;line-height:1;background:none;border:0;cursor:pointer;color:var(--muted)}
.tr-src{margin:2px 0 8px}.tr-src .chip{cursor:pointer;border:0}.tr-src .chip.on{background:#4f46e5!important;color:#fff!important}
ul.tr-list{list-style:none;margin:0;padding:0}
.tr-it{display:flex;gap:12px;justify-content:space-between;align-items:flex-start;padding:10px 0;border-top:1px solid var(--line2)}
.tr-it>div:first-child{min-width:0;flex:1}.tr-it a b{font-weight:600}
.tr-tb{display:flex;gap:4px;flex-shrink:0;flex-wrap:wrap}
.tr-tb button{font:600 12px var(--font,inherit);border:1.5px solid #cbd5e1;background:#fff;color:#334155;border-radius:999px;padding:4px 10px;cursor:pointer}
.tr-tb button.neg.on{background:#d63c3d;border-color:#d63c3d;color:#fff}.tr-tb button.neu.on{background:#64748b;border-color:#64748b;color:#fff}
.tr-tb button.poz.on{background:#2370cd;border-color:#2370cd;color:#fff}.tr-tb button.ux{border-style:dashed;color:#64748b}
.tr-rus{color:#b45309;font-size:11.5px}span.chip.tr-rus{background:#fff7ed!important;color:#b45309!important;border-color:#fed7aa!important}
.tr-ant td.tr-fr{min-width:260px;max-width:480px;white-space:normal}.tr-ant td.tr-fr a,.tr-det a{white-space:normal}.tr-ant td:first-child{min-width:110px}.tr-ant td{vertical-align:top}
.tr-ant select{font:inherit;font-size:13px;border:1px solid #cbd5e1;border-radius:10px;padding:6px 8px;background:#fff}
button.tr-save{font:700 13px var(--font,inherit);border:0;border-radius:10px;padding:7px 14px;color:#fff;cursor:pointer;background:linear-gradient(135deg,#6366f1,#8b5cf6)}
.tr-bar2{position:sticky;bottom:10px;z-index:30;display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;background:#0f172a;color:#fff;border-radius:14px;padding:10px 14px;margin:18px 0;box-shadow:0 12px 30px -12px rgba(15,23,42,.6)}
.tr-bar2[hidden]{display:none}.tr-bar2.tr-bar-mic{position:static;background:#eef2ff;color:#1e3a8a;box-shadow:none;padding:8px 12px;font-size:13.5px}.tr-bar2.tr-bar-mic .ux{color:#1e3a8a;border-color:#c7d2fe}
.tr-ndg summary{cursor:pointer;color:#64748b}.tr-ndg[open] summary{color:#b42324}
.tr-bar2 .small{flex-basis:100%;color:#cbd5e1}.tr-bar2 .ux{background:none;border:1px solid #475569;color:#e2e8f0;border-radius:10px;padding:6px 12px;cursor:pointer;font:inherit;font-size:13px}
@media (max-width:640px){.tr-it{flex-direction:column}.tr-ant th:nth-child(1),.tr-ant td:nth-child(1),.tr-ant th:nth-child(4),.tr-ant td:nth-child(4){display:none}}
.tr-it{display:block}.tr-top{display:flex;gap:12px;justify-content:space-between;align-items:flex-start}.tr-top>div:first-child{min-width:0;flex:1}
.tr-et{display:flex;flex-wrap:wrap;align-items:center;gap:4px;margin-top:6px}
.tr-su,.tr-na{display:inline-block;white-space:normal;text-align:left;font:600 11.5px var(--font,inherit);border-radius:999px;padding:3px 9px;border:1.5px solid transparent}
span.tr-su{background:#eef2ff;color:#3730a3}span.tr-na{background:#fff1f2;color:#9f1239}
button.tr-su,button.tr-na{background:#fff;border-color:#cbd5e1;color:#334155;cursor:pointer;margin:0 4px 4px 0}
button.tr-nd{display:inline-block;font:600 11.5px var(--font,inherit);border-radius:999px;padding:3px 9px;background:#fff;border:1.5px solid #cbd5e1;color:#334155;cursor:pointer;margin:0 4px 4px 0}button.tr-nd.on{background:#b42324;border-color:#b42324;color:#fff;text-decoration:line-through}
button.tr-su.on{background:#6366f1;border-color:#6366f1;color:#fff}button.tr-na.on{background:#e11d48;border-color:#e11d48;color:#fff}
button.tr-ed{font:600 12px var(--font,inherit);background:#fff;border:1.5px solid #c7d2fe;color:#4338ca;border-radius:999px;padding:3px 10px;cursor:pointer}
.tr-edp{display:grid;grid-template-columns:1fr 1fr;gap:12px;background:#f8fafc;border:1px solid var(--line2);border-radius:12px;padding:10px 12px;margin-top:8px}
.tr-eg>div{margin-top:6px}.tr-add{display:flex;gap:6px}.tr-add input{flex:1;min-width:0;font:inherit;font-size:13px;border:1px solid #cbd5e1;border-radius:10px;padding:5px 9px}
.tr-add button{border:1px solid #c7d2fe;background:#fff;color:#4338ca;border-radius:10px;padding:0 11px;font-weight:700;cursor:pointer}
.tr-ant td.tr-etc{min-width:240px;max-width:420px;white-space:normal}.tr-ant .tr-edp{grid-template-columns:1fr}
.tr-2col{display:grid;grid-template-columns:3fr 2fr;gap:14px;align-items:start}
@media (max-width:760px){.tr-edp,.tr-2col{grid-template-columns:1fr}.tr-top{flex-direction:column}}
.tr-ton{display:inline-block;font:700 12px var(--font,inherit);border-radius:999px;padding:4px 11px;color:#fff}
.tr-ton.neg{background:#d63c3d}.tr-ton.neu{background:#64748b}.tr-ton.poz{background:#2370cd}
.tr-it.edit{background:#f8faff;margin:0 -10px;padding:10px;border-radius:12px;box-shadow:inset 0 0 0 1.5px #c7d2fe}
.tr-tb .tr-save{padding:4px 12px;font-size:12px;border-radius:999px}
td.tr-est b{font-size:13px;white-space:nowrap}
.tr-err{color:#b42324;font-weight:600}
.tr-mod{position:fixed;inset:0;z-index:100;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;padding:16px}
.tr-mod[hidden]{display:none}
.tr-box{background:#fff;border-radius:18px;max-width:460px;width:100%;padding:22px;text-align:center;box-shadow:0 24px 60px -20px rgba(15,23,42,.7);max-height:92vh;overflow:auto}
.tr-box h3{margin:12px 0 4px}.tr-box ol{text-align:left;padding-left:20px;line-height:1.6}.tr-box .tr-add{margin-top:8px}
.tr-water{position:relative;width:160px;height:160px;margin:4px auto;border-radius:50%;overflow:hidden;border:4px solid #6366f1;
 background:linear-gradient(180deg,#60a5fa,#2563eb);box-shadow:0 10px 30px -12px rgba(37,99,235,.8)}
.tr-water i{position:absolute;left:50%;width:320px;height:320px;margin-left:-160px;border-radius:42%;transition:top 1.2s ease}
.tr-water .w1{background:#eef2ff;animation:tr-val 6s linear infinite}
.tr-water .w2{background:rgba(238,242,255,.55);border-radius:40%;animation:tr-val 9s linear infinite reverse}
.tr-water span{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font:800 30px var(--font,inherit);color:#1e3a8a;mix-blend-mode:normal;text-shadow:0 1px 0 rgba(255,255,255,.6)}
.tr-water.gata{border-color:#16a34a;background:linear-gradient(180deg,#4ade80,#16a34a)}.tr-water.gata span{color:#fff;text-shadow:none}
@keyframes tr-val{from{transform:rotate(0)}to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.tr-water i{animation:none}}
.tr-idx{font-weight:700}.tr-idx.neg{color:#b42324}.tr-idx.poz{color:#1b5fb4}
"""

# sugestie la atingere / hover pentru coloanele graficului și celulele hărții (titlul elementului, fără biblioteci)
JS = r"""
(function(){var tip=null;function show(el,x,y){if(!tip){tip=document.createElement('div');tip.className='tr-tip';document.body.appendChild(tip)}
tip.textContent=el.getAttribute('aria-label')||el.dataset.tip;tip.style.display='block';var w=tip.offsetWidth;tip.style.left=Math.max(8,Math.min(innerWidth-w-8,x-w/2))+'px';tip.style.top=Math.max(8,y-tip.offsetHeight-12)+'px'}
function hide(){if(tip)tip.style.display='none'}
document.addEventListener('mouseover',function(e){var el=e.target.closest&&e.target.closest('.tr-c,[data-tip]');if(el){if(el.title){el.removeAttribute('title')}show(el,e.clientX,e.clientY)}else hide()});
document.addEventListener('mousemove',function(e){var el=e.target.closest&&e.target.closest('.tr-c,[data-tip]');if(el)show(el,e.clientX,e.clientY)});
document.addEventListener('focusin',function(e){var el=e.target.closest&&e.target.closest('.tr-c,[data-tip]');if(el){var r=el.getBoundingClientRect();if(el.title)el.removeAttribute('title');show(el,r.left+r.width/2,r.top)}});
document.addEventListener('focusout',hide);document.addEventListener('scroll',hide,true);})();
"""
