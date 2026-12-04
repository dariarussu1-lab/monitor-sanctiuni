"""Învățarea tonului știrilor din corectările tale.

Rulează pe GitHub (workflow „ton-corectări”), nu pe Cloudflare:
  python3 site/ton_invata.py --issue $GITHUB_EVENT_PATH   corectările trimise din pagina „Trend știri” (un issue GitHub)
  python3 site/ton_invata.py --nou                         după fiecare monitorizare: doar știrile noi trec prin Claude
  python3 site/ton_invata.py --tot                         reînvață tot (expresii + Claude pe toate știrile)

Ce face:
  1. pune corectările tale în site/continut/ton_manual.json (au întotdeauna ultimul cuvânt);
  2. învață expresii din titlurile corectate (site/continut/ton_invatat.json): o expresie care apare în cel puțin
     2 știri corectate de tine, aproape mereu cu același ton, și pe care cuvintele-cheie le clasificau greșit;
  3. dacă există ANTHROPIC_API_KEY: Claude Haiku citește titlurile având corectările tale ca exemple (prinde și
     sarcasmul / ironia) și scrie rezultatul în site/continut/ton_ai.json. Cost: sub 1 cent pentru toate știrile.
Doar biblioteca standard, plus pachetul „anthropic” pentru pasul 3 (instalat în workflow).
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONT = os.path.join(ROOT, "site", "continut")
sys.path.insert(0, os.path.join(ROOT, "site"))
import ton  # noqa: E402

F_MANUAL = os.path.join(CONT, "ton_manual.json")
F_AI = os.path.join(CONT, "ton_ai.json")
F_INV = os.path.join(CONT, "ton_invatat.json")
F_ET = os.path.join(CONT, "etichete.json")
MODEL = "claude-haiku-5-5"
VERSIUNE_PROMPT = "3"
LOT = 50          # titluri pe cerere
MAX_EXEMPLE = 80  # cele mai recente corectări, date ca exemple
ZILE_AI = 200     # știrile mai vechi rămân pe cuvinte-cheie

CUVINTE_GOALE = set(ton._norm(w) for w in """
si sau dar ca care ce cu de din la in pe pentru despre dupa spre prin fara este sunt a au fost fi va vor mai cel cea cei
cele un o unei unui unor lui lor ei el ea nu se sa isi le l-a i-a doar tot toate acest aceasta acesta acum dintre intre
fostul fosta fostului fostei premier premierul presedinte presedintele deputat deputata deputatul liderul lidera partidul partidului
moldova moldovei republica republicii chisinau chisinaului spune spus declarat afirma anunta
sanctiuni sanctiunile sanctiunilor sanctiune sanctiunea sanctionat sanctionata sanctionati milioane milioanelor milion
lei euro dolari bunuri bunurile bunurilor imobile imobilele licitatie licitatia scoase scoasa scos vanzare dosar dosarul
dosarului dosare cazul procesul instanta instantei judecata judecatorie avocat avocatul procuratura procurorii politia
anuleaza anulat anulate anularea ultima ultimul prima primul ziua anul anului luna luni saptamana despre reactioneaza
санкции санкций санкциям санкциях миллионов миллиона имущество имущества аукцион аукционе дело дела суд суда адвокат
и в во на не что как с со по за от до из у к о об для это его ее их он она они был была были будет
""".split())


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def articole():
    """link -> {titlu, persoane, data, publicatie} din dosarele de mențiuni."""
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "mentiuni", "*.json"))):
        for x in _load(f, []) or []:
            l = x.get("link")
            if not l or not x.get("titlu"):
                continue
            a = out.setdefault(l, {"titlu": x["titlu"], "persoane": [], "data": (x.get("data") or "")[:10],
                                   "publicatie": x.get("publicatie", ""), "original": x.get("titlu_original", "")})
            for p in x.get("persoane") or []:
                if p not in a["persoane"]:
                    a["persoane"].append(p)
    return out


# ------------------------------------------------------------------ 1. corectările din issue
def _eticheta(e):
    e = re.sub(r"\s+", " ", str(e or "")).strip()
    return e[:80] if e and not any(ord(ch) < 32 for ch in e) else ""


def _lista(v):
    if not isinstance(v, list):
        return None
    out = []
    for e in v:
        e = _eticheta(e)
        if e and e not in out:
            out.append(e)
    return out[:12]


def corectări_din_issue(path):
    """[{link, ton: neg/neu/poz/"auto"/None, subiecte: [...]/None, narative: [...]/None}]"""
    ev = _load(path, {}) or {}
    body = ((ev.get("issue") or {}).get("body") or "")
    m = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", body, re.S)
    if not m:
        return []
    try:
        lista = json.loads(m.group(1))
    except ValueError:
        return []
    out = []
    for c in lista if isinstance(lista, list) else []:
        if not (isinstance(c, dict) and isinstance(c.get("link"), str)):
            continue
        t = str(c.get("ton", "") or "").strip().lower()
        d = {"link": c["link"].strip(), "ton": "auto" if t == "auto" else ton.ton_din(t),
             "subiecte": _lista(c.get("subiecte")), "narative": _lista(c.get("narative")),
             "nu_despre": [str(n).strip() for n in c["nu_despre"] if str(n).strip()][:12] if isinstance(c.get("nu_despre"), list) else None}
        if d["ton"] or d["subiecte"] is not None or d["narative"] is not None or d["nu_despre"] is not None:
            out.append(d)
    return out


def etichete_noi(cor):
    """Etichetele adăugate de tine din site („Adaugă nou”) intră în listele din etichete.json."""
    et = _load(F_ET, {}) or {}
    noi = []
    for k in ("subiecte", "narative"):
        lista = et.setdefault(k, [])
        cunoscute = set(e.casefold() for e in lista)
        for c in cor:
            for e in c.get(k) or []:
                if e.casefold() not in cunoscute:
                    lista.append(e)
                    cunoscute.add(e.casefold())
                    noi.append(e)
    if noi:
        _save(F_ET, et)
    return noi


def aplica_corecturi(cor, art, issue=0):
    manual = _load(F_MANUAL, {}) or {}
    azi = dt.date.today().isoformat()
    aplicate, necunoscute = [], []
    for c in cor:
        link = c["link"]
        v = manual.get(link)
        v = dict(v) if isinstance(v, dict) else ({"ton": v} if isinstance(v, str) else {})
        if link not in art and not (c["ton"] == "auto" and v):
            necunoscute.append(link)
            continue
        a = art.get(link) or {}
        if c["ton"] == "auto":  # „Automat”: corectarea de ton dispare (etichetele rămân)
            v.pop("ton", None)
        elif c["ton"]:
            v["ton"] = ton.ETICHETA[c["ton"]]
        for k in ("subiecte", "narative"):
            if c[k] is not None:
                v[k] = c[k]
        if c.get("nu_despre") is not None:  # „nu e despre persoana asta”: știrea dispare din dosarul ei pe site
            if c["nu_despre"]:
                v["nu_despre"] = c["nu_despre"]
            else:
                v.pop("nu_despre", None)
        descr = []
        if c["ton"]:
            descr.append("ton " + ("automat" if c["ton"] == "auto" else ton.ETICHETA[c["ton"]]))
        for k in ("subiecte", "narative"):
            if c[k] is not None:
                descr.append("%s: %s" % (k, ", ".join(c[k]) or "niciunul"))
        if c.get("nu_despre") is not None:
            descr.append("nu e despre: %s" % (", ".join(c["nu_despre"]) or "anulat"))
        if not any(k in v for k in ("ton", "subiecte", "narative", "nu_despre")):
            manual.pop(link, None)
        else:
            v.update({kk: vv for kk, vv in (("titlu", a.get("titlu") or v.get("titlu", "")), ("persoane", a.get("persoane") or v.get("persoane", [])),
                                             ("data", a.get("data") or v.get("data", "")), ("corectat", azi))})
            if issue:  # numărul trimiterii: pagina „Trend știri” știe așa că trimiterea a ajuns pe site
                v["issue"] = issue
            manual[link] = v
        aplicate.append((link, "; ".join(descr)))
    manual.setdefault("_cum", "Corectările tale: linkul articolului și tonul („negativ”, „neutru”, „pozitiv”), plus subiectele "
                              "și narativele alese. Se adaugă din pagina „Trend știri”. Câmpurile care încep cu _ sunt ignorate.")
    _save(F_MANUAL, dict(sorted(manual.items(), key=lambda kv: (not kv[0].startswith("_"), kv[0]))))
    return aplicate, necunoscute


def exemple(art):
    """Corectările tale cu titlu (ton și/sau etichete), cele mai recente primele."""
    manual = _load(F_MANUAL, {}) or {}
    out = []
    for link, v in manual.items():
        if link.startswith("_"):
            continue
        t = ton.ton_din(v)
        d = v if isinstance(v, dict) else {}
        titlu = d.get("titlu") or (art.get(link) or {}).get("titlu", "")
        pers = d.get("persoane") or (art.get(link) or {}).get("persoane", [])
        if titlu and (t or "subiecte" in d or "narative" in d):
            out.append({"link": link, "ton": t, "titlu": titlu, "persoane": pers, "corectat": d.get("corectat") or "",
                        "subiecte": d.get("subiecte"), "narative": d.get("narative")})
    out.sort(key=lambda e: e["corectat"], reverse=True)
    return out


# ------------------------------------------------------------------ 2. expresii învățate
def _cuvinte(titlu, nume):
    w = [x for x in re.findall(r"\w+", ton._norm(titlu)) if not x.isdigit()]
    cand = set()
    for i, x in enumerate(w):
        if len(x) >= 6 and x not in CUVINTE_GOALE and x not in nume:
            cand.add(x)
        if i + 1 < len(w):
            y = w[i + 1]
            if len(x) >= 3 and len(y) >= 3 and not (x in CUVINTE_GOALE and y in CUVINTE_GOALE) and x not in nume and y not in nume:
                cand.add(x + " " + y)
    return cand


def invata_expresii(ex):
    nume = set()
    for p in _load(os.path.join(ROOT, "persons.json"), []) or []:
        for n in [p.get("name", "")] + list(p.get("aliases") or []):
            nume.update(re.findall(r"\w+", ton._norm(n)))
    conexe = _load(os.path.join(CONT, "conexe.json"), []) or []
    conexe = (conexe.get("persoane", []) if isinstance(conexe, dict) else conexe) + (_load(os.path.join(CONT, "organizatii.json"), []) or [])
    for p in conexe:
        if isinstance(p, dict):
            nume.update(re.findall(r"\w+", ton._norm(p.get("nume", ""))))
    manual = _load(F_MANUAL, {}) or {}
    tot, gresit, zile, pers = {}, {}, {}, {}
    for e in (e for e in ex if e["ton"]):
        m = manual.get(e["link"]) if isinstance(manual.get(e["link"]), dict) else {}
        if m.get("nu_despre"):  # știrea nu e (doar) despre persoana ei: tonul ei nu spune nimic despre cuvinte
            continue
        baza = ton.clasifica(e["titlu"], invatat=False)[0]
        d = m.get("data", "")
        for c in _cuvinte(e["titlu"], nume):
            tot.setdefault(c, {"neg": 0, "neu": 0, "poz": 0})[e["ton"]] += 1
            gresit[c] = gresit.get(c, 0) + (baza != e["ton"])
            zile.setdefault(c, set()).add(d or e["link"])
            pers.setdefault(c, set()).add(tuple(sorted(e["persoane"])) or e["link"])
    out = {"neg": [], "neu": [], "poz": []}
    for c, k in tot.items():
        t = max(k, key=k.get)
        n = sum(k.values())
        # prudent: o expresie decide tonul doar dacă e dovedită pe mai multe povești, nu pe o singură știre preluată de
        # mai multe publicații: cel puțin 3 exemple (4 pentru un singur cuvânt), 85% același ton, din cel puțin 3 zile
        # diferite și despre cel puțin 2 persoane (sau grupuri de persoane) diferite; cuvintele generice nu se învață.
        if (k[t] >= (3 if " " in c else 4) and k[t] >= 0.85 * n and gresit.get(c, 0) >= 2
                and len(zile[c]) >= 3 and len(pers[c]) >= 2):
            out[t].append({"expresie": c, "exemple": k[t]})
    for t in out:
        out[t] = sorted(out[t], key=lambda e: (-e["exemple"], e["expresie"]))[:80]
    out["_cum"] = ("Expresii învățate automat din corectările tale (fișierul se rescrie la fiecare corectare). O expresie intră "
                   "aici doar cu dovezi solide: cel puțin 3 știri corectate de tine (4 pentru un singur cuvânt), din cel puțin 3 zile, "
                   "despre cel puțin 2 persoane diferite, aproape mereu cu același ton; cuvintele generice (sancțiuni, milioane, "
                   "bunuri, licitație, dosar…) nu se învață. Se folosesc doar pentru știrile pe care unitatea de analiză nu le-a citit.")
    _save(F_INV, {k: out[k] for k in ("_cum", "neg", "neu", "poz")})
    return out


# ------------------------------------------------------------------ 3. Claude Haiku cu exemplele tale
SISTEM = """Analizezi știri și postări despre persoane sancționate sau vizate de sancțiuni în Republica Moldova.
Pentru fiecare titlu dai trei lucruri.

1. TONUL față de persoana (persoanele) dintre paranteze drepte, adică cum o prezintă știrea:
- neg = defavorabil: acuzații, sancțiuni, dosare, rețineri, condamnări, scheme, critică, ironie sau sarcasm la adresa ei;
- poz = favorabil: o prezintă bine, achitare, ridicarea sancțiunilor, eliberare, laude, sprijin;
- neu = informativ, fără judecată (declarații redate, anunțuri, mențiuni).
Atenție la sarcasm și ironie: un titlu cu cuvinte „pozitive” poate fi o ironie defavorabilă, iar cuvinte ca „dosar” sau
„sancțiuni” nu fac singure o știre negativă. Dă și încrederea ta, de la 0 la 1 (sub 0.7 = nesigur: ironie posibilă,
titlu ambiguu, context lipsă).

2. SUBIECTELE (1–3) despre care e știrea, DOAR din lista de subiecte de mai jos.

3. NARATIVELE pe care textul le PROMOVEAZĂ (nu cele pe care le relatează critic sau le demontează), DOAR din lista de narative
de mai jos. Narativele se judecă din perspectiva SOCIETĂȚII (ce rău îi fac societății și statului: neîncredere în instituții,
panică, dezbinare, subminarea parcursului european), NU din perspectiva persoanei: persoana e prezumată nevinovată cât timp nu
există o condamnare definitivă, deci a relata acuzații sau dosare împotriva ei nu e un narativ. Presa care doar relatează faptele nu promovează niciun narativ: listă goală. Narativele apar mai ales în
postările de pe Telegram sau în presa de propagandă, ori în declarațiile redate fără distanță critică.

Exemplele corectate de utilizatoare au întotdeauna dreptate: urmează-i judecata (și la ton, și la etichete).
Răspunde DOAR cu JSON, fără alt text:
{"r": [[număr, "neg"|"neu"|"poz", încredere, ["subiect", ...], ["narativ", ...]], ...]} câte un element pentru fiecare titlu."""


def _liste():
    et = _load(F_ET, {}) or {}
    return [str(e) for e in et.get("subiecte") or []], [str(e) for e in et.get("narative") or []]


def _bloc_exemple(ex):
    su, na = _liste()
    linii = ["Lista de subiecte: " + "; ".join(su), "Lista de narative: " + "; ".join(na), ""]
    if not ex:
        return "\n".join(linii + ["Nu există încă exemple corectate."])
    linii.append("Exemple corectate de utilizatoare:")
    for e in ex[:MAX_EXEMPLE]:
        parti = []
        if e["ton"]:
            parti.append("ton " + e["ton"])
        if e.get("subiecte") is not None:
            parti.append("subiecte: " + (", ".join(e["subiecte"]) or "—"))
        if e.get("narative") is not None:
            parti.append("narative: " + (", ".join(e["narative"]) or "niciunul"))
        linii.append("- [%s] %s → %s" % (", ".join(e["persoane"][:3]), e["titlu"][:220], "; ".join(parti)))
    return "\n".join(linii)


def _potriveste(v, lista):
    """Etichetele întoarse de Claude, păstrate doar dacă sunt în listă (fără să conteze majusculele)."""
    m = {e.casefold(): e for e in lista}
    out = []
    for e in v if isinstance(v, list) else []:
        e = m.get(str(e).strip().casefold())
        if e and e not in out:
            out.append(e)
    return out


def _cere(client, ex_text, lot):
    su, na = _liste()
    linii = "\n".join("%d. [%s] %s" % (i + 1, ", ".join(a["persoane"][:3]), a["titlu"][:240]) for i, (_, a) in enumerate(lot))
    r = client.messages.create(
        model=MODEL, max_tokens=8000, output_config={"effort": "low"},
        system=[{"type": "text", "text": SISTEM + "\n\n" + ex_text}],
        messages=[{"role": "user", "content": "Titluri:\n" + linii}])
    if r.stop_reason not in ("end_turn", "stop_sequence"):
        return {}
    text = "".join(b.text for b in r.content if b.type == "text")
    rez = {}
    m = re.search(r"\{.*\}", text, re.S)
    try:
        for el in (json.loads(m.group(0)).get("r") or []) if m else []:
            c = float(el[2]) if len(el) > 2 else 0.5
            rez[int(el[0])] = {"ton": el[1], "incredere": round(min(1.0, max(0.0, c)), 2),
                               "subiecte": _potriveste(el[3] if len(el) > 3 else [], su),
                               "narative": _potriveste(el[4] if len(el) > 4 else [], na)}
    except (ValueError, TypeError, IndexError, AttributeError):
        for i, t in re.findall(r"(\d+)\D{1,6}(neg|neu|poz)\b", text):
            rez[int(i)] = {"ton": t, "incredere": 0.5}
    return {lot[i - 1][0]: v for i, v in rez.items() if 1 <= i <= len(lot) and v["ton"] in ton.ETICHETA}


def clasifica_ai(art, ex, doar_noi, persoane=None):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None, "fără cheie ANTHROPIC_API_KEY: rămân cuvintele-cheie și expresiile învățate"
    try:
        import anthropic
    except ImportError:
        return None, "pachetul anthropic nu e instalat"
    ai = _load(F_AI, {}) or {}
    amprenta = hashlib.sha1(json.dumps([VERSIUNE_PROMPT, MODEL, _liste()] +
                                       [[e["link"], e["ton"], e.get("subiecte"), e.get("narative")] for e in ex[:MAX_EXEMPLE]],
                                       ensure_ascii=False).encode()).hexdigest()[:12]
    lim = (dt.date.today() - dt.timedelta(days=ZILE_AI)).isoformat()
    # știrile la care ai pus deja și tonul, și subiectele, și narativele nu mai au nevoie de Claude
    complete = set(e["link"] for e in ex if e["ton"] and e.get("subiecte") is not None and e.get("narative") is not None)
    candid = [(l, a) for l, a in sorted(art.items(), key=lambda kv: kv[1]["data"], reverse=True)
              if a["data"] >= lim and l not in complete]
    if doar_noi:  # după monitorizare: doar știrile încă necitite
        candid = [(l, a) for l, a in candid if l not in ai]
    elif persoane is not None:
        # după o corectare: se recitesc doar știrile persoanelor din corectări (plus cele necitite). Restul își păstrează
        # tonul: o recitire a tuturor schimba de fiecare dată, la întâmplare, câteva zeci de tonuri care nu aveau legătură
        # cu corectarea și dura ~3 minute. Recitirea completă rămâne la „Run workflow” (--tot).
        candid = [(l, a) for l, a in candid if l not in ai or set(a["persoane"]) & persoane]
    if not candid:
        return 0, "nimic nou de citit"
    client = anthropic.Anthropic()
    ex_text = _bloc_exemple(ex)
    vechi = {k: v for k, v in ai.items() if not k.startswith("_")}
    nou = {}
    for i in range(0, len(candid), LOT):
        try:
            nou.update(_cere(client, ex_text, candid[i:i + LOT]))
        except anthropic.APIError as e:  # fără credit, rețea etc.: păstrăm ce avem
            print("Claude: eroare", type(e).__name__, getattr(e, "message", ""))
            break
    if not nou:
        return 0, "Unitatea de analiză nu a răspuns; rămân rezultatele de dinainte"
    schimbate = sum(1 for l, v in nou.items() if l in vechi and ton.ton_din(vechi[l]) != v["ton"])
    cu_narativ = sum(1 for v in nou.values() if v.get("narative"))
    ai_nou = dict(vechi)
    ai_nou.update(nou)
    for l in complete:
        ai_nou.pop(l, None)
    meta = {"_cum": "Tonul, subiectele și narativele date de Claude Haiku cu corectările tale ca exemple (scris automat de "
                    "site/ton_invata.py). Corectările tale din ton_manual.json au prioritate.",
            "_exemple": amprenta, "_model": MODEL,
            "_actualizat": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    _save(F_AI, dict(meta, **dict(sorted(ai_nou.items()))))
    return len(nou), "%d știri citite de unitatea de analiză (%d cu ton schimbat față de citirea anterioară, %d cu narative)" % (
        len(nou), schimbate, cu_narativ)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", help="fișierul evenimentului GitHub (issue cu corectări)")
    ap.add_argument("--nou", action="store_true", help="doar știrile încă necitite de Claude")
    ap.add_argument("--tot", action="store_true", help="reînvață tot")
    ap.add_argument("--rezumat", default="", help="unde se scrie rezumatul (pentru comentariul de pe GitHub)")
    a = ap.parse_args()
    ton.incarca_manual(CONT)
    art = articole()
    rez = []
    persoane = None
    if a.issue:
        cor = corectări_din_issue(a.issue)
        noi = etichete_noi(cor)
        try:
            nr = int(((_load(a.issue, {}) or {}).get("issue") or {}).get("number") or 0)
        except (TypeError, ValueError):
            nr = 0
        aplicate, necunoscute = aplica_corecturi(cor, art, nr)
        persoane = set(p for c in cor for p in (art.get(c["link"]) or {}).get("persoane", []))
        rez.append("✅ Am salvat %d corectări." % len(aplicate))
        for l, d in aplicate[:30]:
            rez.append("- %s → **%s** (%s)" % ((art.get(l) or {}).get("titlu", l)[:120], d, l))
        if noi:
            rez.append("🏷 Etichete noi adăugate în liste: " + ", ".join(noi))
        if necunoscute:
            rez.append("⚠️ %d linkuri nu sunt în dosarele de știri și au fost ignorate." % len(necunoscute))
    ex = exemple(art)
    if a.issue or a.tot:
        inv = invata_expresii(ex)
        n = sum(len(inv[t]) for t in ("neg", "neu", "poz"))
        rez.append("🧠 Expresii învățate din toate corectările tale (%d): %s" % (
            n, "; ".join("%s → %s" % (e["expresie"], ton.ETICHETA[t]) for t in ("neg", "neu", "poz") for e in inv[t][:8]) or "încă niciuna (e nevoie de cel puțin 3 știri despre cel puțin 2 persoane)"))
    ton.incarca_manual(CONT)
    _, msg = clasifica_ai(art, ex, doar_noi=a.nou and not a.issue and not a.tot, persoane=None if a.tot else persoane)
    rez.append("🤖 " + msg + ".")
    rez.append("Site-ul se actualizează automat în câteva minute.")
    text = "\n".join(rez)
    print(text)
    if a.rezumat:
        with open(a.rezumat, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")


if __name__ == "__main__":
    main()
