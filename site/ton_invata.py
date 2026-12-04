"""Învățarea tonului știrilor din corecturile tale.

Rulează pe GitHub (workflow „ton-corecturi”), nu pe Cloudflare:
  python3 site/ton_invata.py --issue $GITHUB_EVENT_PATH   corecturile trimise din pagina „Trend știri” (un issue GitHub)
  python3 site/ton_invata.py --nou                         după fiecare monitorizare: doar știrile noi trec prin Claude
  python3 site/ton_invata.py --tot                         reînvață tot (expresii + Claude pe toate știrile)

Ce face:
  1. pune corecturile tale în site/continut/ton_manual.json (au întotdeauna ultimul cuvânt);
  2. învață expresii din titlurile corectate (site/continut/ton_invatat.json): o expresie care apare în cel puțin
     2 știri corectate de tine, aproape mereu cu același ton, și pe care cuvintele-cheie le clasificau greșit;
  3. dacă există ANTHROPIC_API_KEY: Claude Haiku citește titlurile având corecturile tale ca exemple (prinde și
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
MODEL = "claude-haiku-5-5"
VERSIUNE_PROMPT = "1"
LOT = 50          # titluri pe cerere
MAX_EXEMPLE = 80  # cele mai recente corecturi, date ca exemple
ZILE_AI = 200     # știrile mai vechi rămân pe cuvinte-cheie

CUVINTE_GOALE = set(ton._norm(w) for w in """
si sau dar ca care ce cu de din la in pe pentru despre dupa spre prin fara este sunt a au fost fi va vor mai cel cea cei
cele un o unei unui unor lui lor ei el ea nu se sa isi le l-a i-a doar tot toate acest aceasta acesta acum dintre intre
fostul fosta fostului fostei premier premierul presedinte presedintele deputat deputata deputatul liderul lidera partidul partidului
moldova moldovei republica republicii chisinau chisinaului spune spus declarat afirma anunta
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


# ------------------------------------------------------------------ 1. corecturile din issue
def corecturi_din_issue(path):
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
        if isinstance(c, dict) and isinstance(c.get("link"), str):
            t = str(c.get("ton", "")).strip().lower()
            out.append((c["link"].strip(), "auto" if t == "auto" else ton.ton_din(t)))
    return [(l, t) for l, t in out if t]


def aplica_corecturi(cor, art):
    manual = _load(F_MANUAL, {}) or {}
    azi = dt.date.today().isoformat()
    aplicate, necunoscute = [], []
    for link, t in cor:
        if t == "auto":  # „lasă automat”: corectura veche dispare
            if manual.pop(link, None) is not None:
                aplicate.append((link, "auto"))
            continue
        if link not in art:
            necunoscute.append(link)
            continue
        a = art[link]
        manual[link] = {"ton": ton.ETICHETA[t], "titlu": a["titlu"], "persoane": a["persoane"], "data": a["data"], "corectat": azi}
        aplicate.append((link, t))
    manual.setdefault("_cum", "Corecturi ale tonului: linkul articolului și „negativ”, „neutru” sau „pozitiv” (text simplu sau "
                              "{\"ton\": …}). Se adaugă din pagina „Trend știri” → butoanele de lângă fiecare știre. "
                              "Câmpurile care încep cu _ sunt ignorate.")
    _save(F_MANUAL, dict(sorted(manual.items(), key=lambda kv: (not kv[0].startswith("_"), kv[0]))))
    return aplicate, necunoscute


def exemple(art):
    """Corecturile tale cu titlu, cele mai recente primele."""
    manual = _load(F_MANUAL, {}) or {}
    out = []
    for link, v in manual.items():
        if link.startswith("_"):
            continue
        t = ton.ton_din(v)
        titlu = (v.get("titlu") if isinstance(v, dict) else "") or (art.get(link) or {}).get("titlu", "")
        pers = (v.get("persoane") if isinstance(v, dict) else None) or (art.get(link) or {}).get("persoane", [])
        if t and titlu:
            out.append({"link": link, "ton": t, "titlu": titlu, "persoane": pers,
                        "corectat": (v.get("corectat") if isinstance(v, dict) else "") or ""})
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
    for p in (conexe.get("persoane", []) if isinstance(conexe, dict) else conexe):
        if isinstance(p, dict):
            nume.update(re.findall(r"\w+", ton._norm(p.get("nume", ""))))
    tot, gresit, zile = {}, {}, {}
    for e in ex:
        baza = ton.clasifica(e["titlu"], invatat=False)[0]
        d = (_load(F_MANUAL, {}).get(e["link"]) or {})
        d = d.get("data", "") if isinstance(d, dict) else ""
        for c in _cuvinte(e["titlu"], nume):
            tot.setdefault(c, {"neg": 0, "neu": 0, "poz": 0})[e["ton"]] += 1
            gresit[c] = gresit.get(c, 0) + (baza != e["ton"])
            zile.setdefault(c, set()).add(d or e["link"])
    out = {"neg": [], "neu": [], "poz": []}
    for c, k in tot.items():
        t = max(k, key=k.get)
        n = sum(k.values())
        # cel puțin 2 exemple (3 pentru un singur cuvânt), din zile diferite (nu aceeași știre în mai multe publicații)
        if k[t] >= (2 if " " in c else 3) and k[t] >= 0.8 * n and gresit.get(c, 0) >= 2 and len(zile[c]) >= 2:
            out[t].append({"expresie": c, "exemple": k[t]})
    for t in out:
        out[t] = sorted(out[t], key=lambda e: (-e["exemple"], e["expresie"]))[:80]
    out["_cum"] = ("Expresii învățate automat din corecturile tale (fișierul se rescrie la fiecare corectură). O expresie intră "
                   "aici dacă apare în cel puțin 2 știri corectate de tine, aproape mereu cu același ton, și cuvintele-cheie "
                   "le clasificaseră greșit. Se folosesc pentru știrile pe care Claude nu le-a citit.")
    _save(F_INV, {k: out[k] for k in ("_cum", "neg", "neu", "poz")})
    return out


# ------------------------------------------------------------------ 3. Claude Haiku cu exemplele tale
SISTEM = """Clasifici tonul unor știri despre persoane sancționate sau vizate de sancțiuni în Republica Moldova.
Pentru fiecare titlu spui cum o prezintă știrea pe persoana (persoanele) dintre paranteze drepte:
- neg = defavorabil: acuzații, sancțiuni, dosare, rețineri, condamnări, scheme, critică, ironie sau sarcasm la adresa ei;
- poz = favorabil: o prezintă bine, achitare, ridicarea sancțiunilor, eliberare, laude, sprijin;
- neu = informativ, fără judecată (declarații redate, anunțuri, mențiuni).
Atenție la sarcasm și ironie: un titlu cu cuvinte „pozitive” poate fi o ironie defavorabilă, iar cuvinte ca „dosar” sau
„sancțiuni” nu fac singure o știre negativă. Exemplele corectate de utilizatoare au întotdeauna dreptate: urmează-i judecata.
Pentru fiecare titlu dă și încrederea ta, de la 0 la 1 (sub 0.7 = nesigur: ironie posibilă, titlu ambiguu, context lipsă).
Răspunde DOAR cu JSON, fără alt text: {"r": [[număr, "neg"|"neu"|"poz", încredere], ...]} câte un element pentru fiecare titlu."""


def _bloc_exemple(ex):
    if not ex:
        return "Nu există încă exemple corectate."
    linii = ["Exemple corectate de utilizatoare (titlu → ton corect):"]
    for e in ex[:MAX_EXEMPLE]:
        linii.append("- [%s] %s → %s" % (", ".join(e["persoane"][:3]), e["titlu"][:220], e["ton"]))
    return "\n".join(linii)


def _cere(client, ex_text, lot):
    linii = "\n".join("%d. [%s] %s" % (i + 1, ", ".join(a["persoane"][:3]), a["titlu"][:240]) for i, (_, a) in enumerate(lot))
    r = client.messages.create(
        model=MODEL, max_tokens=4000, output_config={"effort": "low"},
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
            rez[int(el[0])] = {"ton": el[1], "incredere": round(min(1.0, max(0.0, c)), 2)}
    except (ValueError, TypeError, IndexError, AttributeError):
        for i, t in re.findall(r"(\d+)\D{1,6}(neg|neu|poz)\b", text):
            rez[int(i)] = {"ton": t, "incredere": 0.5}
    return {lot[i - 1][0]: v for i, v in rez.items() if 1 <= i <= len(lot) and v["ton"] in ton.ETICHETA}


def clasifica_ai(art, ex, doar_noi):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None, "fără cheie ANTHROPIC_API_KEY: rămân cuvintele-cheie și expresiile învățate"
    try:
        import anthropic
    except ImportError:
        return None, "pachetul anthropic nu e instalat"
    ai = _load(F_AI, {}) or {}
    amprenta = hashlib.sha1(json.dumps([VERSIUNE_PROMPT, MODEL] + [[e["link"], e["ton"]] for e in ex[:MAX_EXEMPLE]],
                                       ensure_ascii=False).encode()).hexdigest()[:12]
    lim = (dt.date.today() - dt.timedelta(days=ZILE_AI)).isoformat()
    manual = set(e["link"] for e in ex)
    candid = [(l, a) for l, a in sorted(art.items(), key=lambda kv: kv[1]["data"], reverse=True)
              if a["data"] >= lim and l not in manual]
    if doar_noi and ai.get("_exemple") == amprenta:
        candid = [(l, a) for l, a in candid if l not in ai]
    # altfel (corecturi noi sau --tot): Claude recitește toate știrile cu exemplele noi
    if not candid:
        return 0, "nimic nou de citit"
    client = anthropic.Anthropic()
    ex_text = _bloc_exemple(ex)
    vechi = {k: v for k, v in ai.items() if not k.startswith("_")}
    nou, schimbate = {}, 0
    for i in range(0, len(candid), LOT):
        try:
            nou.update(_cere(client, ex_text, candid[i:i + LOT]))
        except anthropic.APIError as e:  # fără credit, rețea etc.: păstrăm ce avem
            print("Claude: eroare", type(e).__name__, getattr(e, "message", ""))
            break
    if not nou:
        return 0, "Claude nu a răspuns; rămân rezultatele de dinainte"
    schimbate = sum(1 for l, v in nou.items() if l in vechi and ton.ton_din(vechi[l]) != v["ton"])
    complet = len(nou) >= len(candid)
    ai_nou = dict(vechi)
    ai_nou.update(nou)
    for l in manual:
        ai_nou.pop(l, None)
    meta = {"_cum": "Tonul dat de Claude Haiku cu corecturile tale ca exemple (scris automat de site/ton_invata.py). "
                    "Corecturile tale din ton_manual.json au prioritate.",
            # amprenta exemplelor se schimbă doar când toate știrile au fost recitite cu exemplele noi
            "_exemple": amprenta if complet else ai.get("_exemple", ""), "_model": MODEL,
            "_actualizat": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    _save(F_AI, dict(meta, **dict(sorted(ai_nou.items()))))
    return len(nou), "%d știri citite de Claude, %d cu ton schimbat față de citirea anterioară" % (len(nou), schimbate)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", help="fișierul evenimentului GitHub (issue cu corecturi)")
    ap.add_argument("--nou", action="store_true", help="doar știrile încă necitite de Claude")
    ap.add_argument("--tot", action="store_true", help="reînvață tot")
    ap.add_argument("--rezumat", default="", help="unde se scrie rezumatul (pentru comentariul de pe GitHub)")
    a = ap.parse_args()
    ton.incarca_manual(CONT)
    art = articole()
    rez = []
    if a.issue:
        cor = corecturi_din_issue(a.issue)
        aplicate, necunoscute = aplica_corecturi(cor, art)
        rez.append("✅ Am salvat %d corecturi de ton." % len(aplicate))
        for l, t in aplicate[:30]:
            rez.append("- %s → **%s** (%s)" % ((art.get(l) or {}).get("titlu", l)[:120], "automat" if t == "auto" else ton.ETICHETA[t], l))
        if necunoscute:
            rez.append("⚠️ %d linkuri nu sunt în dosarele de știri și au fost ignorate." % len(necunoscute))
    ex = exemple(art)
    if a.issue or a.tot:
        inv = invata_expresii(ex)
        n = sum(len(inv[t]) for t in ("neg", "neu", "poz"))
        rez.append("🧠 Expresii învățate din toate corecturile tale (%d): %s" % (
            n, "; ".join("%s → %s" % (e["expresie"], ton.ETICHETA[t]) for t in ("neg", "neu", "poz") for e in inv[t][:8]) or "încă niciuna (e nevoie de cel puțin 2 exemple asemănătoare)"))
    ton.incarca_manual(CONT)
    _, msg = clasifica_ai(art, ex, doar_noi=a.nou and not a.issue and not a.tot)
    rez.append("🤖 " + msg + ".")
    rez.append("Site-ul se actualizează singur în câteva minute.")
    text = "\n".join(rez)
    print(text)
    if a.rezumat:
        with open(a.rezumat, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")


if __name__ == "__main__":
    main()
