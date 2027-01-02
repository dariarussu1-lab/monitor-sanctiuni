#!/usr/bin/env python3
"""„Buletin Informativ: Monitorul Sancțiunilor RM” — buletinul lunar OSINT (PDF, uz intern), în stilul buletinului model „The Feed”.

Pe 1 ale lunii, după sumarul lunar, se generează buletinul pentru luna precedentă și se trimite ca PDF
DOAR în canalul privat de ciorne (admin_chat_id), împreună cu o fișă de verificare. Nu ajunge în canalul public.

Pașii:
  1. adună știrile unice ale lunii din dosare (data/mentiuni), cu nivelul sursei (A1–A5), tonul și tipul;
  2. calculează indicatorii fără AI: listele oficiale, atenția presei, Telegram, presa de stat rusă;
  3. Claude (rav_model din config) scrie „Pe scurt”, evaluarea RAV cu probabilități, subiectele pe secțiuni,
     calendarul și punctele deschise, DOAR din materialele date (trimiterile {n} devin hyperlinkuri);
  4. verificarea automată (trimiteri, cifre, „condamnat” fără sursă, dizolvări, formulări interzise);
  5. HTML → PDF (WeasyPrint), salvat în data/rapoarte/buletin/ și trimis în canalul de ciorne.

Folosire:
  python3 buletin.py                 # luna precedentă (pe 1 ale lunii)
  python3 buletin.py 2026-11         # o lună anume
  python3 buletin.py 2026-11 --analiza fisier.json --dry-run   # test: analiza dată, fără Claude și fără Telegram
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import monitor as m  # noqa: E402

CONT = os.path.join(HERE, "site", "continut")
OUT = os.path.join(m.DATA, "rapoarte", "buletin")

SECTIUNI = [
    ("liste", "I. LISTELE DE SANCȚIUNI ȘI DECIZIILE OFICIALE"),
    ("justitie", "II. JUSTIȚIE, DOSARE ȘI URMĂRIRE PENALĂ"),
    ("politic", "III. ACTIVITATE POLITICĂ ȘI ORGANIZAȚII ASOCIATE"),
    ("financiar", "IV. BUNURI, FINANȚE ȘI REȚELE"),
    ("informational", "V. SPAȚIUL INFORMAȚIONAL"),
    ("international", "VI. DIMENSIUNEA INTERNAȚIONALĂ"),
]
REGIMURI = [("list:eu", "Uniunea Europeană"), ("list:ofac", "SUA (OFAC)"), ("list:uk", "Regatul Unit"),
            ("list:canada", "Canada"), ("list:ch", "Elveția (SECO)")]
PROB = {"aproape sigur": "90–99%", "foarte probabil": "75–90%", "probabil": "55–75%",
        "șanse egale": "45–55%", "puțin probabil": "20–45%", "foarte puțin probabil": "1–20%"}
E = m.esc

SYSTEM = """Ești analist OSINT senior și redactezi în limba română buletinul lunar de UZ INTERN „{titlu}”, despre regimul de sancțiuni legat de Republica Moldova: persoanele sancționate din registru, persoanele conexe și organizațiile asociate (partide, fundații, rețele, companii), listele UE, SUA, Regatul Unit, Canada, Elveția și lista națională a RM, dosarele penale, bunurile, spațiul informațional.

Lucrezi EXCLUSIV cu materialele numerotate primite (titlul știrii, uneori descrierea articolului, publicația, nivelul sursei A1–A5). Nu adăuga fapte, cifre, date sau nume din afara lor. Unde ai doar titlul, nu afirma mai mult decât spune titlul.

TRIMITERI: orice propoziție cu un fapt din perioadă se încheie cu trimiterea {{n}} (sau {{n, m}}) la materialul care o susține; ea devine automat numele publicației, ca hyperlink, de ex. „... a anunțat Procuratura Anticorupție {{12}}.” Nu scrie numele publicației lângă {{n}}. Fiecare cifră, sumă și dată din text trebuie să apară în materialul citat.

FORMULĂRI OBLIGATORII:
- Fără condamnare definitivă: „este acuzat”, „potrivit acuzării”, „potrivit sursei”. „Condamnat” DOAR dacă materialul citat spune explicit condamnare; precizează instanța și dacă e în primă instanță sau definitivă exact ca în material.
- Desemnarea într-o listă de sancțiuni nu este o condamnare. Nu califica persoanele (fără „infractor”, „trădător”, „criminal”, „vinovat”).
- La dizolvarea sau declararea neconstituțională a partidelor NU scrie nimic despre căi de atac sau caracterul definitiv/irevocabil al hotărârii (nici „rămâne în vigoare”, „a fost menținută”, „CSJ a lăsat în vigoare”).
- Română literară corectă: fără dublă atenuare („ar fi avut, probabil,”), fără construcții calchiate („sunt relatați în căutare”, „potrivit declarațiilor relatate”), ortografie consecventă (bașcan, nu bașkan); verifică acordul și diacriticele.
- FIECARE propoziție din "puncte" are propria trimitere {{n}}, inclusiv prima propoziție a paragrafului (nu doar cea următoare).
- Nu scrie observații despre materiale sau despre monitorizare: fără „Materialul este asociat ...”, „în monitorizare”, „materialul menționează”, „conținutul ... nu este redat în materialele disponibile”, „sursele nu precizează”. Ce nu se știe se scrie doar la "puncte_deschise".
- Numește persoanele direct („Ilan Șor”), niciodată „o persoană din registru”.
- Pozițiile părților le atribui: „a declarat”, „susține”, „(poziție atribuită)”. Presa de stat rusă și canalele Telegram neverificate le tratezi ca surse de narative, nu de fapte.
- Ora, unde apare, este ora Chișinăului. Textele sunt sobre, neutre, fără emoji.

STRUCTURA (răspunsul este DOAR JSON, conform schemei):
- "sinteza": 2–3 propoziții BLUF despre luna analizată.
- "subiecte": 6–14 subiecte, fiecare un eveniment sau un fir de evenimente; "sectiune" una dintre: liste (modificări în liste, decizii oficiale de sancționare/ridicare), justitie (dosare, procese, sentințe, extrădări, căutare internațională), politic (partide, alegeri, Găgăuzia, organizații asociate), financiar (bunuri, confiscări, licitații, rețele financiare, A7, criptomonede, companii), informational (narative, campanii, presa de stat rusă, canale Telegram), international (decizii și declarații ale statelor și organizațiilor străine). "eticheta": „Actualizare” dacă subiectul continuă unul din buletinul precedent (lista e dată), altfel „Nou”. "context": o propoziție de context pentru „Actualizare” (din buletinul precedent sau din fișe, fără trimitere), altfel "". "puncte": 2–4 paragrafe scurte (1–2 propoziții fiecare) cu trimiteri {{n}}; poți marca 1–3 cuvinte-cheie cu **bold**. "surse": numerele materialelor folosite (max 6, cele mai solide primele, preferă A1/A2). "persoane": numele din registru vizate, exact cum apar în materiale.
- "pe_scurt": 5–7 puncte, cele mai importante evoluții ale lunii, câte 1–2 propoziții, fiecare cu "subiecte" = numerele subiectelor (1 = primul din lista ta "subiecte"); fără {{n}} aici.
- "evaluare": 3–5 judecăți RAV. "tip": risc / amenintare / vulnerabilitate. "domeniu": ex. „Eludarea sancțiunilor”, „Securitate informațională”, „Integritate electorală”, „Recuperarea bunurilor”. "text": judecata, cu motivarea („Concluzia se bazează pe: ...”) și alternativa luată în calcul, 3–4 propoziții, fără {{n}}. "probabilitate": un termen din scara: aproape sigur, foarte probabil, probabil, șanse egale, puțin probabil, foarte puțin probabil. "incredere": scăzută / moderată / ridicată (scăzută dacă se sprijină doar pe A4/A5 sau pe titluri). "tendinta": Nou / În creștere / Stabil / În scădere. "subiecte": numerele subiectelor pe care se sprijină.
- "calendar": termene VIITOARE (după sfârșitul perioadei) anunțate în materiale: ședințe de judecată, termene de sancțiuni, alegeri; "data" AAAA-LL-ZZ, "eveniment" scurt, "surse" [n]. Listă goală dacă nu există.
- "puncte_deschise": 2–5 întrebări rămase fără răspuns public la sfârșitul perioadei (ce nu s-a confirmat, ce urmează), fiecare o propoziție.

Ignoră știrile care doar pomenesc în treacăt o persoană și reluările unor evenimente vechi. Dacă materialele sunt puține, spune asta în sinteză și coboară încrederea."""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["sinteza", "pe_scurt", "evaluare", "subiecte", "calendar", "puncte_deschise"],
    "properties": {
        "sinteza": {"type": "string"},
        "pe_scurt": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["eticheta", "text", "subiecte"],
            "properties": {"eticheta": {"type": "string", "enum": ["Nou", "Actualizare"]}, "text": {"type": "string"},
                           "subiecte": {"type": "array", "items": {"type": "integer"}}}}},
        "evaluare": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["tip", "domeniu", "text", "probabilitate", "incredere", "tendinta", "subiecte"],
            "properties": {"tip": {"type": "string", "enum": ["risc", "amenintare", "vulnerabilitate"]},
                           "domeniu": {"type": "string"}, "text": {"type": "string"},
                           "probabilitate": {"type": "string", "enum": list(PROB)},
                           "incredere": {"type": "string", "enum": ["scăzută", "moderată", "ridicată"]},
                           "tendinta": {"type": "string", "enum": ["Nou", "În creștere", "Stabil", "În scădere"]},
                           "subiecte": {"type": "array", "items": {"type": "integer"}}}}},
        "subiecte": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["sectiune", "titlu", "eticheta", "context", "puncte", "surse", "persoane"],
            "properties": {"sectiune": {"type": "string", "enum": [k for k, _ in SECTIUNI]},
                           "titlu": {"type": "string"}, "eticheta": {"type": "string", "enum": ["Nou", "Actualizare"]},
                           "context": {"type": "string"}, "puncte": {"type": "array", "items": {"type": "string"}},
                           "surse": {"type": "array", "items": {"type": "integer"}},
                           "persoane": {"type": "array", "items": {"type": "string"}}}}},
        "calendar": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["data", "eveniment", "surse"],
            "properties": {"data": {"type": "string"}, "eveniment": {"type": "string"},
                           "surse": {"type": "array", "items": {"type": "integer"}}}}},
        "puncte_deschise": {"type": "array", "items": {"type": "string"}}}}


# ───────────────────────── date ─────────────────────────

def registru():
    """Numele monitorizate → (id pe site, tip: sancționat / conex / organizație)."""
    out = {}
    for p in m.load_json(os.path.join(HERE, "persons.json"), []):
        out[p["name"]] = (p["id"], "sancționat")
    for p in m.load_json(os.path.join(m.DATA, "persoane_auto.json"), {}).get("persoane", []):
        n = str(p.get("n", ""))
        out[p["name"]] = (p.get("id", ""), "organizație" if n.startswith("O") else "conex")
    return out


def tonuri():
    ai = m.load_json(os.path.join(CONT, "ton_ai.json"), {})
    man = m.load_json(os.path.join(CONT, "ton_manual.json"), {})
    conv = {"negativ": "neg", "neutru": "neu", "pozitiv": "poz"}
    t = {k: v.get("ton") for k, v in ai.items() if isinstance(v, dict)}
    t.update({k: conv.get(v.get("ton"), v.get("ton")) for k, v in man.items() if isinstance(v, dict) and v.get("ton")})
    return t


def descrieri(items, limit):
    """Descrierea articolelor (og:description), păstrată în cache; pe GitHub site-urile răspund, local nu."""
    path = os.path.join(OUT, "descrieri.json")
    cache = m.load_json(path, {})
    n = 0
    for x in items:
        link = x["link"]
        if link in cache or n >= limit or "news.google." in link:
            x["descriere"] = cache.get(link, "")
            continue
        n += 1
        try:
            cache[link] = m.meta_description(m.fetch(link, timeout=20, retries=1))
        except Exception:  # noqa: BLE001
            cache[link] = ""
        x["descriere"] = cache[link]
        time.sleep(0.3)
    if n:
        os.makedirs(OUT, exist_ok=True)
        m.save_json(path, cache)


def categorii(x):
    c = x.get("interes_national") or []
    return [c] if isinstance(c, str) else list(c)


def relevant(x):
    """Ca pe site și în canal: o postare Telegram intră doar dacă e despre sancțiuni/dosare sau are o categorie
    „De ce contează” (interes național); felicitările, vremea etc. rămân doar în dosare. Presa intră toată."""
    if not (x.get("neverificat") or x["tip"] == "telegram"):
        return True
    return bool(categorii(x) or m.national_threats(x["titlu"]) or m.sanctions_related(x["titlu"]))


def colecteaza(start, end, cfg):
    # modificările din liste NU se iau din dosare: acolo apar și prima citire a entităților nou monitorizate
    # și reordonări tehnice ale aliasurilor (ex. 04.12 și 07.12.2026); desemnările reale vin din tabelul cu date
    uniq = [x for x in m.period_mentions(start, end) if x["tip"] != "sanctiune" and relevant(x)]
    reg, ton = registru(), tonuri()
    for x in uniq:
        pub = x.get("publicatie") or m.domain(x["link"])
        x["pub"] = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]", "", re.sub(r"^Telegram\s*·\s*", "", pub)).strip() or pub
        x["nivel"] = m.source_level(pub, x["link"])
        x["stat_rus"] = m.state_media(pub, x["link"])
        x["tg"] = x["tip"] == "telegram" or "t.me/" in x["link"]
        x["ton"] = ton.get(x["link"]) or ton.get(x.get("link_google", ""))
        x["tipuri"] = sorted({reg.get(p, ("", "sancționat"))[1] for p in x["persoane"]})
    if cfg.get("descrieri", True):
        descrieri(uniq, cfg.get("descrieri_max", 150))
    return uniq, reg


def liste_oficiale(state):
    """Persoanele/organizațiile din registru prezente în fiecare listă (din memoria monitorului, la data generării)."""
    rows = []
    for key, nume in REGIMURI:
        d = state.get(key) or {}
        if not d:
            continue
        pers = {str(p) for e in d.values() for p in (e.get("persons") or [])}
        rows.append((nume, len(pers), len(d)))
    return rows


def desemnari(state, start, end):
    """Intrările din liste (cu persoane din registru) a căror dată de desemnare cade în perioadă."""
    out = []
    for key, nume in REGIMURI:
        for e in (state.get(key) or {}).values():
            if not e.get("persons"):
                continue
            d = None
            for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                try:
                    d = dt.datetime.strptime((e.get("date") or "")[:10], fmt).date()
                    break
                except ValueError:
                    pass
            if d and start <= d <= end:
                out.append((d, nume, (e.get("names") or [""])[0]))
    return sorted(out)


def indicatori(uniq, reg):
    per = {}
    for x in uniq:
        for n in x["persoane"]:
            r = per.setdefault(n, {"subiecte": 0, "neg": 0, "neu": 0, "poz": 0, "tg": 0, "stat": 0, "pub": {}})
            r["subiecte"] += 1
            if x["ton"] in ("neg", "neu", "poz"):
                r[x["ton"]] += 1
            r["tg"] += x["tg"]
            r["stat"] += x["stat_rus"]
            if not x["tg"]:
                r["pub"][x["pub"]] = r["pub"].get(x["pub"], 0) + 1
    return sorted(per.items(), key=lambda kv: (-kv[1]["subiecte"], kv[0]))


def canal_tg(link):
    p = urllib.parse.urlparse(link).path.strip("/").split("/")
    return (p[1] if p and p[0] == "s" and len(p) > 1 else (p[0] if p else "")).lower()


# ───────────────────────── analiza (Claude) ─────────────────────────

def material(uniq, reg, label, start, end, precedent):
    fise = {}
    for f in sorted(os.listdir(os.path.join(m.DATA, "persons"))):
        d = m.load_json(os.path.join(m.DATA, "persons", f), {})
        if d.get("name"):
            fise[d["name"]] = d.get("summary", "")
    for fn in ("conexe.json", "organizatii.json"):
        for c in m.load_json(os.path.join(CONT, fn), []):
            fise[c.get("nume", "")] = c.get("rezumat", "")
    vizate = {n for x in uniq for n in x["persoane"]}
    lines = [f"Perioada: {label} ({start.strftime('%d.%m.%Y')} – {end.strftime('%d.%m.%Y')}). "
             f"Termenele din calendar trebuie să fie după {end.strftime('%d.%m.%Y')}.", ""]
    if precedent:
        lines += ["SUBIECTELE BULETINULUI PRECEDENT (pentru eticheta „Actualizare”):"]
        lines += [f"- {t}" for t in precedent] + [""]
    lines.append("REZUMATELE FIȘELOR (context, nu fapte din perioadă):")
    lines += [f"- {k} [{reg.get(k, ('', 'sancționat'))[1]}]: {v[:400]}" for k, v in fise.items() if k in vizate]
    lines += ["", "MATERIALELE PERIOADEI ({n} = numărul pentru trimiteri):"]
    for i, x in enumerate(uniq, 1):
        tag = [x["nivel"]] + (["presă de stat rusă"] if x["stat_rus"] else []) + (["Telegram, neverificat"] if x["tg"] else [])
        t = f"{{{i}}} {x['data']} · {x['tip']} · {', '.join(x['persoane'])} · {x['pub']} ({', '.join(tag)}) · {x['titlu']}"
        if x.get("titlu_original"):
            t += f" [original: {x['titlu_original'][:200]}]"
        if x.get("descriere"):
            t += f" — Descriere: {x['descriere'][:500]}"
        if x.get("alte_publicatii"):
            t += f" (preluată și de {', '.join(x['alte_publicatii'][:5])})"
        if categorii(x):
            t += f" · interes național: {', '.join(categorii(x))}"
        lines.append(t)
    if not uniq:
        lines.append("Niciunul.")
    return "\n".join(lines)


def analiza_claude(text, cfg, titlu):
    import anthropic  # instalat în workflow doar pentru pașii lunari

    client = anthropic.Anthropic()
    req = dict(model=cfg.get("model", "claude-opus-5-5"), max_tokens=64000,
               system=SYSTEM.format(titlu=titlu), messages=[{"role": "user", "content": text}],
               output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}})
    try:
        try:
            with client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **req) as s:
                resp = s.get_final_message()
        except (TypeError, anthropic.BadRequestError):
            with client.messages.stream(**req) as s:
                resp = s.get_final_message()
    except anthropic.APIStatusError as e:
        raise SystemExit(f"Analiza nu a putut fi generată (eroare API {e.status_code}).")
    except anthropic.APIConnectionError:
        raise SystemExit("Analiza nu a putut fi generată (eroare de conexiune).")
    if resp.stop_reason == "refusal":
        raise SystemExit("Analiza a fost refuzată de model pentru această perioadă.")
    raw = "\n".join(b.text for b in resp.content if b.type == "text")
    u = resp.usage
    cost = (u.input_tokens * 4 + u.output_tokens * 20) / 1e6
    print(f"Claude: {u.input_tokens} tokeni intrare, {u.output_tokens} ieșire (~{cost:.2f} $)")
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])


# ───────────────────────── verificare ─────────────────────────

REFS = re.compile(r"[{\[]\s*(\d+(?:\s*[,;]\s*\d+)*)\s*[}\]]")
INTERZISE = [(r"\binfractor|\btrădător|\b(?:este|e|un|o) criminal\b|\bvinovat", "calificare a persoanei"),
             (r"o persoană din registru", "„o persoană din registru” în loc de nume"),
             (r"\bdovedit\b", "„dovedit” fără hotărâre definitivă?")]


def nums(s):
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+", re.sub(r"(\d)[.,](\d{3})\b", r"\1\2", s or ""))}


def fraze(p):
    """Propozițiile unui paragraf; citatele „...” rămân întregi."""
    prot = re.sub(r"„[^”]*”", lambda mt: mt.group(0).replace(" ", "\x02"), p)
    return [x.replace("\x02", " ") for x in re.split(r"(?<=[.!?])\s+(?=[A-ZȘȚĂÂÎ„])", prot) if x.strip()]


META = re.compile(r"\bîn monitorizare\b|materialele disponibile|\bnu (?:este|sunt) (?:redat|precizat|detaliat)|"
                  r"\bmaterialul (?:este|a fost) asociat|\bsursele (?:citate )?nu (?:precizează|indică|redau)", re.I)
DIZOLVARE_STATUT = re.compile(r"(?=.*\b(?:dizolv|neconstituțional))(?=.*\b(?:în vigoare|menținut|menține|definitiv|irevocabil|"
                              r"cale[a]? de atac|căi de atac|contesta))", re.I | re.S)


def curata(a):
    """Înainte de randare (cerința din 02.01.2027: erorile de acest fel nu se mai admit): scoate propozițiile-observație
    despre materiale sau monitorizare și pe cele despre statutul hotărârilor de dizolvare; o propoziție fără trimitere
    primește trimiterea propoziției următoare din același paragraf, altfel e scoasă. Întoarce lista celor scoase."""
    scoase = []
    for s in a.get("subiecte", []):
        noi = []
        for p in s.get("puncte", []):
            fr = fraze(p)
            out = []
            for i, prop in enumerate(fr):
                prop = re.sub(r"^Materialul (?:menționează|semnalează|arată)\b", "Presa semnalează", prop)
                if META.search(prop) or DIZOLVARE_STATUT.search(REFS.sub("", prop)):
                    scoase.append(prop)
                    continue
                if not REFS.search(prop) and len(prop) > 25:
                    urm = next((REFS.findall(x) for x in fr[i + 1:] if REFS.search(x)), None)
                    if not urm:
                        scoase.append(prop)
                        continue
                    prop = re.sub(r"\s*([.!?])$", lambda mt: " {" + ", ".join(urm) + "}" + mt.group(1), prop, count=1)
                out.append(prop)
            if out:
                noi.append(" ".join(out))
        s["puncte"] = noi
    # aceleași observații despre materiale nu rămân nici în sinteză, „Pe scurt”, evaluare sau punctele deschise
    def fara_meta(text):
        out = []
        for prop in fraze(text or ""):
            if META.search(prop):
                scoase.append(prop)
            else:
                out.append(prop)
        return " ".join(out)
    if a.get("sinteza"):
        a["sinteza"] = fara_meta(a["sinteza"])
    for blk in a.get("pe_scurt", []) + a.get("evaluare", []):
        blk["text"] = fara_meta(blk.get("text", ""))
    a["puncte_deschise"] = [x for x in a.get("puncte_deschise", []) if not META.search(x)]
    return scoase


def fara_refs(text):
    """Textul fără trimiterile {n}, fără spațiul rămas înaintea punctuației („britanic .” → „britanic.”)."""
    return re.sub(r"\s+([.,;:!?)])", r"\1", REFS.sub("", text or ""))


def cap(titlu, nr):
    """Titlul capitolului cu numărul lui în ordinea din document (fără goluri, ex. V → VII)."""
    rom = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]
    return f"{rom[nr - 1]}. " + re.sub(r"^[IVX]+\.\s*", "", titlu)


def verifica(a, uniq, end):
    """Problemele găsite automat; fiecare e un rând de text pentru fișa de verificare."""
    probleme = []
    nsub = len(a.get("subiecte", []))

    def cited(text):
        ids = [int(n) for g in REFS.findall(text) for n in re.findall(r"\d+", g)]
        bad = [i for i in ids if not 1 <= i <= len(uniq)]
        return [uniq[i - 1] for i in ids if 1 <= i <= len(uniq)], bad

    for i, s in enumerate(a.get("subiecte", []), 1):
        tit = s.get("titlu", "")
        if not s.get("surse") and not any(REFS.search(p) for p in s.get("puncte", [])):
            probleme.append(f"Subiectul „{tit}”: nicio sursă.")
        for p in s.get("puncte", []):
            for prop in fraze(p):
                src, bad = cited(prop)
                scurt = prop[:140]
                if bad:
                    probleme.append(f"„{tit}”: trimitere inexistentă {bad}.")
                if re.search(r"dizolv|neconstituțional", prop, re.I) and re.search(
                        r"cale[a]? de atac|căi de atac|definitiv|irevocabil|contesta", prop, re.I):
                    probleme.append(f"„{tit}”: dizolvare + căi de atac/caracter definitiv (regula ta): „{scurt}”")
                if META.search(prop):
                    probleme.append(f"„{tit}”: observație despre materiale/monitorizare: „{scurt}”")
                for rx, why in INTERZISE:
                    if re.search(rx, prop, re.I):
                        probleme.append(f"„{tit}”: {why}: „{scurt}”")
                if not src:
                    if len(prop) > 25:
                        probleme.append(f"„{tit}”: frază fără sursă: „{scurt}”")
                    continue
                # cifrele trebuie să apară în titlurile/descrierile citate (ziua și anul publicării sunt permise)
                txt = " ".join(x["titlu"] + " " + x.get("titlu_original", "") + " " + x.get("descriere", "")
                               + " " + x["data"][8:10] + " " + x["data"][:4] for x in src)
                lipsa = sorted(n for n in nums(REFS.sub("", prop)) - nums(txt) if len(n) > 1 or int(n) > 1)
                if lipsa:
                    probleme.append(f"„{tit}”: cifre care nu apar în sursele citate ({', '.join(lipsa)}): „{scurt}”")
                if re.search(r"condamn", prop, re.I) and not re.search(
                        r"condamn|осужд|приговор|sentin|închisoare|pușcări|executare|лишени[ея] свободы", txt, re.I):
                    probleme.append(f"„{tit}”: „condamnat” fără ca sursa citată să spună condamnare: „{scurt}”")
    for blk in a.get("pe_scurt", []) + a.get("evaluare", []):
        bad = [n for n in blk.get("subiecte", []) if not 1 <= n <= nsub]
        if bad:
            probleme.append(f"Trimitere la subiect inexistent {bad}: „{blk.get('text', '')[:100]}”")
    for c in a.get("calendar", []):
        try:
            if dt.date.fromisoformat(c["data"][:10]) <= end:
                probleme.append(f"Calendar: „{c['eveniment']}” are data {c['data']}, nu e după perioadă (scos).")
        except ValueError:
            probleme.append(f"Calendar: dată nevalidă „{c.get('data')}” (scos).")
    return probleme


# ───────────────────────── HTML / PDF ─────────────────────────

def zi(d):
    d = dt.date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.day} {m.MONTHS_RO[d.month - 1]} {d.year}"


def md(text):
    t = E(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)


class Doc:
    def __init__(self, uniq, reg, adresa):
        self.uniq, self.reg, self.adresa = uniq, reg, adresa.rstrip("/")

    def sursa(self, x, nivel=True):
        name = x["pub"] + (" (Telegram)" if x["tg"] and "telegram" not in x["pub"].lower() else "")
        tag = [x["nivel"]] if nivel else []
        if x["stat_rus"]:
            tag.append("presă de stat rusă")
        if x["tg"]:
            tag.append("neverificat")
        return (f'<a href="{E(x["link"])}">{E(name)}</a>' + (f' <span class="niv">({E(", ".join(tag))})</span>' if tag else ""))

    def refs(self, text):
        """{n} → numele publicației, hyperlink; ** → bold; numele din registru → link la profil."""
        def rep(mt):
            ids = [int(n) for n in re.findall(r"\d+", mt.group(1)) if 1 <= int(n) <= len(self.uniq)]
            links = [f'<a href="{E(self.uniq[i - 1]["link"])}">{E(self.uniq[i - 1]["pub"])}</a>' for i in dict.fromkeys(ids)]
            return "(" + "; ".join(links) + ")" if links else ""
        out = REFS.sub(lambda mt: "\x00" + mt.group(1) + "\x01", text)
        out = md(out)
        out = re.sub("\x00([^\x01]*)\x01", lambda mt: rep(mt), out)
        out = re.sub(r"\s+([,.;:])", r"\1", out)
        return self.persoane(out)

    def persoane(self, h):
        for name, (pid, _) in sorted(self.reg.items(), key=lambda kv: -len(kv[0])):
            if pid and name in h:
                h = re.sub(r"(?<![\w>„\"])" + re.escape(name) + r"(?![\w<])",
                           f'<a class="p" href="{self.adresa}/persoane/{pid}/">{E(name)}</a>', h, count=1)
        return h


CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm;
  @bottom-left { content: "@TITLU@ · uz intern"; font: 7.5pt Inter, sans-serif; color: #3c5a8a; }
  @bottom-right { content: "pagina " counter(page) " din " counter(pages); font: 7.5pt Inter, sans-serif; color: #3c5a8a; } }
body { font-family: Inter, "DejaVu Sans", sans-serif; font-size: 9.2pt; line-height: 1.42; color: #1b2433; }
a { color: #1d4ed8; text-decoration: none; } a.p { color: #0f2747; border-bottom: 0.5pt dotted #6b7fa3; }
.top { display: flex; justify-content: space-between; color: #0f2747; font-weight: 700; font-size: 11pt; }
.top i { font-weight: 400; color: #3c5a8a; font-size: 8.5pt; }
h1 { font-size: 17pt; margin: 6pt 0 2pt; color: #0f2747; }
.meta { color: #3c5a8a; font-size: 8.4pt; margin-bottom: 8pt; }
.bluf { border-left: 3pt solid #6d28d9; background: #f4f1fb; padding: 6pt 9pt; margin: 8pt 0; }
.bar { page-break-after: avoid; background: #0f2747; color: #fff; font-weight: 700; padding: 4pt 8pt; margin: 12pt 0 6pt; font-size: 10pt; }
.sec { page-break-after: avoid; color: #0f2747; font-weight: 700; font-size: 10.5pt; border-bottom: 1.2pt solid #0f2747; margin: 14pt 0 6pt; padding-bottom: 2pt; }
.row { display: flex; gap: 7pt; margin: 4pt 0; } .row > div { flex: 1; }
.row > .tag { align-self: flex-start; }
.st .tag { min-width: 0; padding: 0 5pt; margin-left: 4pt; }
.tag { display: inline-block; min-width: 44pt; text-align: center; font-size: 7pt; font-weight: 700; border-radius: 2pt; padding: 1pt 3pt; color: #fff; }
.Nou { background: #15803d; } .Actualizare { background: #d97706; }
.risc { background: #1d4ed8; } .amenintare { background: #b91c1c; } .vulnerabilitate { background: #a16207; }
.ev { border: 0.8pt solid #c9b8ee; background: #faf8fe; padding: 4pt 8pt; margin-top: 6pt; }
.ev h3 { margin: 2pt 0 4pt; font-size: 9.5pt; color: #4c1d95; }
.st { margin: 9pt 0 3pt; font-weight: 700; color: #0f2747; page-break-after: avoid; display: flex; align-items: flex-start; gap: 3pt; }
.st .tt { flex: 1; } .st .tg { white-space: nowrap; flex: none; }
.nr { display: inline-block; background: #1d4ed8; color: #fff; font-size: 8pt; padding: 0 4pt; border-radius: 2pt; margin-right: 4pt; }
.lvl { font-size: 7pt; font-weight: 700; border-radius: 6pt; padding: 0 4pt; margin-left: 3pt; color: #fff; }
.A1 { background: #15803d; } .A2 { background: #1d4ed8; } .A3 { background: #64748b; } .A4 { background: #b45309; } .A5 { background: #7c3aed; }
.nes { background: #fee2e2; color: #991b1b; }
ul.pt { margin: 2pt 0 2pt 0; padding-left: 12pt; } ul.pt li { margin: 2pt 0; }
.ctx { color: #475569; font-size: 8.4pt; font-style: italic; margin: 1pt 0 2pt; }
.src { font-size: 7.8pt; color: #475569; margin: 2pt 0 6pt; } .niv { color: #64748b; }
table { width: 100%; border-collapse: collapse; font-size: 8.3pt; margin: 4pt 0 8pt; }
th { background: #e8eef7; color: #0f2747; text-align: left; padding: 3pt 4pt; }
td { border-bottom: 0.5pt solid #d5deea; padding: 2.5pt 4pt; vertical-align: top; }
td.n, th.n { text-align: right; white-space: nowrap; }
.note { font-size: 8pt; color: #475569; } .small { font-size: 7.6pt; }
.subiect { page-break-inside: avoid; }
"""


def font_css():
    path = os.path.join(HERE, "site", "fonturi.css")
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def render(a, uniq, reg, cfg, start, end, label, state, probleme):
    doc = Doc(uniq, reg, cfg.get("adresa_site", "https://monitor-sanctiuni.pages.dev"))
    titlu = cfg.get("titlu", "Monitorul Sancțiunilor RM")
    # subiectele, pe secțiuni, renumerotate
    order = sorted(range(len(a["subiecte"])), key=lambda i: ([k for k, _ in SECTIUNI].index(a["subiecte"][i]["sectiune"]), i))
    nr = {old + 1: new for new, old in enumerate(order, 1)}

    def subref(lst):
        lst = sorted({nr[n] for n in lst if n in nr})
        if not lst:
            return ""
        return f" (subiect{'ele' if len(lst) > 1 else 'ul'} {', '.join(map(str, lst))})"

    surse_txt = len({x["pub"] for x in uniq})
    h = [f'<div class="top"><span>{E(titlu)}</span><i>uz intern</i></div>',
         f"<h1>Buletin Informativ: {E(titlu)}</h1>",
         f'<div class="meta">Buletin lunar OSINT · sancțiuni și Republica Moldova · {E(label.capitalize())} · Interval: {start.strftime("%d.%m.%Y")}, 00:00 – '
         f'{end.strftime("%d.%m.%Y")}, 23:59 (ora Chișinăului) · {surse_txt} surse · {len(uniq)} subiecte de presă unice · '
         f'generat {m.local().strftime("%d.%m.%Y, %H:%M")}</div>']
    if a.get("sinteza"):
        h.append(f'<div class="bluf"><b>Pe scurt, luna:</b> {doc.persoane(md(fara_refs(a["sinteza"])))}</div>')
    h.append('<div class="bar">Pe scurt</div>')
    for p in a.get("pe_scurt", []):
        h.append(f'<div class="row"><span class="tag {E(p["eticheta"])}">{E(p["eticheta"])}</span>'
                 f'<div>{doc.persoane(md(fara_refs(p["text"])))}{subref(p.get("subiecte", []))}</div></div>')
    if a.get("evaluare"):
        h.append('<div class="ev"><h3>[EVALUARE] Riscuri, amenințări, vulnerabilități</h3>')
        nume = {"risc": "risc", "amenintare": "amenințare", "vulnerabilitate": "vulnerabilitate"}
        for e in a["evaluare"]:
            pr = e["probabilitate"]
            h.append(f'<div class="row"><span class="tag {E(e["tip"])}">{nume[e["tip"]]}</span><div><b>{E(e["domeniu"])}.</b> '
                     f'{doc.persoane(md(fara_refs(e["text"])))} <b>Probabilitate: {E(pr)} ({PROB[pr]}).</b> '
                     f'Încredere: <b>{E(e["incredere"])}</b>. {E(e["tendinta"])}.{subref(e.get("subiecte", []))}</div></div>')
        h.append("</div>")

    cur, k, ncap = None, 0, 0
    for old in order:
        s = a["subiecte"][old]
        k += 1
        if s["sectiune"] != cur:
            cur = s["sectiune"]
            ncap += 1
            h.append(f'<div class="bar">{cap(dict(SECTIUNI)[cur], ncap)}</div>')
            if cur == "liste":
                h += tabel_liste(state, uniq, doc, start, end)
            if cur == "informational":
                h += tabel_informational(uniq, doc, state)
        ids = [i for i in s.get("surse", []) if 1 <= i <= len(uniq)]
        for p in s.get("puncte", []):
            ids += [int(n) for g in REFS.findall(p) for n in re.findall(r"\d+", g) if 1 <= int(n) <= len(uniq)]
        ids = list(dict.fromkeys(ids))
        src = [uniq[i - 1] for i in ids]
        lv = sorted({x["nivel"] for x in src})
        badge = f'<span class="lvl {lv[0]}">{lv[0]}</span>' if lv else ""
        if src and all(x["nivel"] in ("A4", "A5") for x in src):
            badge += '<span class="lvl nes">neverificat</span>'
        h.append(f'<div class="subiect"><div class="st"><span class="nr">{k}</span><span class="tt">{doc.persoane(E(s["titlu"]))}</span>'
                 f'<span class="tg"><span class="tag {E(s["eticheta"])}">{E(s["eticheta"])}</span>{badge}</span></div>')
        if s.get("context") and s["eticheta"] == "Actualizare":
            h.append(f'<div class="ctx">Context: {doc.persoane(md(fara_refs(s["context"])))}</div>')
        h.append('<ul class="pt">' + "".join(f"<li>{doc.refs(p)}</li>" for p in s.get("puncte", [])) + "</ul>")
        h.append(f'<div class="src"><b>Surse:</b> {"; ".join(doc.sursa(x) for x in src)}</div></div>')
    if "liste" not in {s["sectiune"] for s in a["subiecte"]} and liste_oficiale(state):
        ncap += 1
        h.append(f'<div class="bar">{cap(dict(SECTIUNI)["liste"], ncap)}</div>')
        h.append('<p class="note">Nicio decizie de sancționare nouă nu a fost reținută ca subiect în această lună.</p>')
        h += tabel_liste(state, uniq, doc, start, end)

    h.append(f'<div class="bar">{cap("CALENDAR ȘI PUNCTE DESCHISE", ncap + 1)}</div>')
    cal = []
    for c in a.get("calendar", []):
        try:
            if dt.date.fromisoformat(c["data"][:10]) > end:
                cal.append(c)
        except ValueError:
            pass
    if cal:
        h.append('<div class="sec">Calendar</div><table><tr><th>Data</th><th>Eveniment</th><th>Sursa anunțului</th></tr>')
        for c in sorted(cal, key=lambda c: c["data"]):
            src = "; ".join(doc.sursa(uniq[i - 1]) for i in c.get("surse", []) if 1 <= i <= len(uniq))
            h.append(f'<tr><td style="white-space:nowrap">{E(zi(c["data"][:10]))}</td><td>{doc.persoane(E(c["eveniment"]))}</td><td>{src}</td></tr>')
        h.append("</table>")
    else:
        h.append('<p class="note">Materialele lunii nu anunță termene viitoare.</p>')
    if a.get("puncte_deschise"):
        h.append('<div class="sec">Puncte deschise</div><ul class="pt">'
                 + "".join(f"<li>{doc.persoane(md(REFS.sub('', p)))}</li>" for p in a["puncte_deschise"]) + "</ul>")

    h += anexe(uniq, reg, doc, start, end)
    body = "\n".join(h)
    return (f'<!DOCTYPE html><html lang="ro"><head><meta charset="utf-8"><title>Buletin Informativ: {E(titlu)} · {E(label)}</title>'
            f"<style>{font_css()}{CSS.replace('@TITLU@', titlu)}</style></head><body>{body}</body></html>")


def tabel_liste(state, uniq, doc, start, end):
    h = []
    rows = liste_oficiale(state)
    if rows:
        h.append('<div class="sec">Situația în listele oficiale (persoane și organizații din registru)</div>'
                 '<table><tr><th>Regim</th><th class="n">Din registru, în listă</th><th class="n">Intrări monitorizate</th></tr>'
                 + "".join(f'<tr><td>{E(n)}</td><td class="n">{a}</td><td class="n">{b}</td></tr>' for n, a, b in rows)
                 + '</table><p class="note small">Numărătoarea e făcută de monitor din listele oficiale descărcate, la data generării buletinului; '
                   'lista națională a RM (date.gov.md) e urmărită ca pagină, fără numărătoare.</p>')
    des = desemnari(state, start, end)
    h.append('<div class="sec">Desemnări cu data în perioadă (din listele oficiale)</div>')
    if des:
        h.append('<table><tr><th>Data</th><th>Regim</th><th>Nume în listă</th></tr>'
                 + "".join(f'<tr><td style="white-space:nowrap">{d.strftime("%d.%m.%Y")}</td><td>{E(r)}</td><td>{E(n)}</td></tr>'
                           for d, r, n in des) + "</table>")
    else:
        h.append('<p class="note">Nicio persoană sau organizație din registru nu are în listele UE, Regatul Unit sau Canada '
                 'o desemnare datată în această perioadă (lista SUA nu publică data desemnării).</p>')
    return h


def titlu_lista(x, state):
    """Titlul pentru listele din buletin: în română (cel rămas în rusă se traduce, ca în canal) și cu „…” dacă e tăiat."""
    t = m.clean_title(x["titlu"])
    if re.search(r"[А-Яа-яЁё]{3}", t):
        t = m.to_ro(state, t) or t
    if x.get("tg") and len(t) >= 90 and not re.search(r"[.!?…»”\")]$", t):  # postările Telegram vin tăiate
        t = re.sub(r"\s+\S*$", "", t) + "…"
    return t


def tabel_informational(uniq, doc, state=None):
    h = []
    tgs = [x for x in uniq if x["tg"]]
    if tgs:
        per = {}
        for x in tgs:
            for n in x["persoane"]:
                r = per.setdefault(n, [0, set(), {}])
                r[0] += 1
                r[1].add(canal_tg(x["link"]))
                for cat in categorii(x):
                    r[2][cat] = r[2].get(cat, 0) + 1
        h.append(f'<div class="sec">Telegram: postări despre persoanele monitorizate ({len(tgs)} postări, '
                 f'{len({canal_tg(x["link"]) for x in tgs})} canale; neverificat)</div>'
                 '<table><tr><th>Persoana / organizația</th><th class="n">Postări</th><th class="n">Canale</th><th>Categorie „interes național” (cele mai frecvente)</th></tr>')
        for n, (c, ch, cats) in sorted(per.items(), key=lambda kv: -kv[1][0])[:12]:
            top = ", ".join(f"{E(k)} ({v})" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])[:2])
            h.append(f'<tr><td>{doc.persoane(E(n))}</td><td class="n">{c}</td><td class="n">{len(ch)}</td><td>{top or "—"}</td></tr>')
        h.append('</table><p class="note small">Identificare automată după nume și cuvinte-cheie, din canalele urmărite de monitor; '
                 'postările nu au fost verificate.</p>')
    sr = [x for x in uniq if x["stat_rus"]]
    if sr:
        h.append(f'<div class="sec">Presa de stat rusă despre persoanele monitorizate ({len(sr)} materiale)</div><ul class="pt">'
                 + "".join(f'<li>{x["data"][8:10]}.{x["data"][5:7]} · {doc.persoane(E(titlu_lista(x, state if state is not None else {})))} — {doc.sursa(x)}</li>'
                           for x in sr[:12]) + "</ul>")
    return h


def anexe(uniq, reg, doc, start, end):
    h = ['<div class="bar" style="page-break-before: always">ANEXE</div>',
         '<div class="sec">A. Atenția presei pe persoane și organizații</div>',
         '<table><tr><th>Nume</th><th>Tip</th><th class="n">Subiecte</th><th class="n">Ton −/0/+</th><th class="n">Telegram</th>'
         '<th class="n">Presă rusă de stat</th><th>Publicații principale</th></tr>']
    for n, r in indicatori(uniq, reg):
        pubs = ", ".join(E(p) for p, _ in sorted(r["pub"].items(), key=lambda kv: -kv[1])[:3])
        h.append(f'<tr><td>{doc.persoane(E(n))}</td><td>{E(reg.get(n, ("", "sancționat"))[1])}</td><td class="n">{r["subiecte"]}</td>'
                 f'<td class="n">{r["neg"]}/{r["neu"]}/{r["poz"]}</td><td class="n">{r["tg"]}</td><td class="n">{r["stat"]}</td><td>{pubs}</td></tr>')
    h.append('</table><p class="note small">„Subiecte” = știri unice (aceeași știre din mai multe publicații sau în RO/RU se numără o dată). '
             'Tonul vine din corectările tale, apoi din modelul învățat (Trend știri); orientativ.</p>')
    niv = m.load_json(os.path.join(CONT, "niveluri_surse.json"), {}).get("niveluri", {})
    h.append('<div class="sec">B. Legendă</div><table><tr><th>Nivel</th><th>Ce înseamnă</th></tr>'
             + "".join(f'<tr><td><span class="lvl {k}">{k}</span> {E(v.get("nume", ""))}</td><td>{E(v.get("descriere", ""))}</td></tr>'
                       for k, v in niv.items()) + "</table>")
    h.append('<table><tr><th>Termen de probabilitate</th><th class="n">Interval</th></tr>'
             + "".join(f'<tr><td>{E(k)}</td><td class="n">{v}</td></tr>' for k, v in PROB.items())
             + '</table><p class="note small">Insigna de lângă titlul subiectului = cel mai bun nivel între sursele lui; '
               '„neverificat” = subiect susținut doar de surse A4/A5. Etichete: Nou = apare prima dată; Actualizare = continuă un subiect '
               'din buletinul precedent. Mențiunea într-o sursă nu înseamnă confirmare. Persoanele fără condamnare definitivă sunt prezumate nevinovate.</p>')
    h.append(f'<div class="sec">C. Toate materialele lunii ({len(uniq)})</div><table class="small"><tr><th>Nr.</th><th>Data</th><th>Titlu</th><th>Sursa</th></tr>')
    for i, x in enumerate(uniq, 1):
        h.append(f'<tr><td class="n">{i}</td><td style="white-space:nowrap">{x["data"][8:10]}.{x["data"][5:7]}</td>'
                 f'<td>{E(m.clean_title(x["titlu"]))}</td><td>{doc.sursa(x)}</td></tr>')
    h.append("</table>")
    return h


def pdf(html_text, path):
    from weasyprint import HTML
    HTML(string=html_text, base_url=HERE).write_pdf(path)


# ───────────────────────── Telegram ─────────────────────────

def trimite_document(token, chat_id, path, caption):
    """sendDocument (multipart); întoarce True la reușită."""
    b = uuid.uuid4().hex
    with open(path, "rb") as f:
        data = f.read()
    parts = []
    for k, v in (("chat_id", str(chat_id)), ("caption", caption), ("parse_mode", "HTML")):
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{os.path.basename(path)}"\r\n'
                 f"Content-Type: application/pdf\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendDocument", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return bool(json.load(r).get("ok"))
        except Exception as e:  # noqa: BLE001
            print(f"Telegram sendDocument: {e}", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    return False


# ───────────────────────── main ─────────────────────────

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("perioada", nargs="?", default="auto", help="auto (luna precedentă) sau AAAA-LL")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--state", default=os.path.join(HERE, "state", "state.json"))
    ap.add_argument("--analiza", help="fișier JSON cu analiza (test; fără Claude)")
    ap.add_argument("--material", help="scrie materialul trimis lui Claude în acest fișier și se oprește")
    ap.add_argument("--dry-run", action="store_true", help="nu trimite nimic în Telegram")
    ap.add_argument("--fara-descrieri", action="store_true", help="nu descarcă descrierile articolelor")
    a = ap.parse_args()

    full = m.load_json(a.config, {})
    m.TZ = m.ZoneInfo(full.get("timezone", "Europe/Chisinau"))
    cfg = {"titlu": "Monitorul Sancțiunilor RM", "model": full.get("rav_model", "claude-opus-5-5"), **full.get("buletin", {})}
    if a.fara_descrieri:
        cfg["descrieri"] = False
    state = m.load_json(a.state, {})
    start, end, label, fname = m.report_period(a.perioada)
    uniq, reg = colecteaza(start, end, cfg)
    print(f"Buletin {label}: {len(uniq)} subiecte de presă unice")

    os.makedirs(OUT, exist_ok=True)
    prev_m = (start - dt.timedelta(days=1)).strftime("%Y-%m")
    precedent = [s["titlu"] for s in m.load_json(os.path.join(OUT, f"{prev_m}.json"), {}).get("subiecte", [])]
    text = material(uniq, reg, label, start, end, precedent)
    if a.material:
        with open(a.material, "w", encoding="utf-8") as f:
            f.write(SYSTEM.format(titlu=cfg["titlu"]) + "\n\n=====\n\n" + text)
        print("Material scris în", a.material)
        return
    if a.analiza:
        analiza = m.load_json(a.analiza, {})
    elif os.environ.get("ANTHROPIC_API_KEY"):
        analiza = analiza_claude(text, cfg, cfg["titlu"])
    else:
        sys.exit("Lipsește ANTHROPIC_API_KEY: buletinul are nevoie de analiza Claude.")
    scoase = curata(analiza)
    for prop in scoase:
        print("  scos înainte de randare:", prop[:140])
    m.save_json(os.path.join(OUT, f"{fname}.json"), analiza)

    probleme = verifica(analiza, uniq, end)
    doc = render(analiza, uniq, reg, cfg, start, end, label, state, probleme)
    base = os.path.join(OUT, f"Monitorul_Sanctiunilor_RM_{fname}")
    pdf(doc, base + ".pdf")
    ver = ["🔎 <b>Verificare automată a buletinului</b>"]
    ver += [f"• {E(p)}" for p in probleme[:25]] or ["Nu am găsit probleme: toate trimiterile există, cifrele apar în sursele citate."]
    if len(probleme) > 25:
        ver.append(f"… și încă {len(probleme) - 25} (în {os.path.basename(base)}.verificare.md)")
    with open(base + ".verificare.md", "w", encoding="utf-8") as f:
        f.write("\n".join(["# Verificare automată", ""] + [f"- {p}" for p in probleme]) + "\n")
    print(f"PDF: {base}.pdf · {len(probleme)} observații la verificare")
    for p in probleme:
        print("  -", p)

    admin = m.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or full.get("admin_chat_id"))
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if a.dry_run or not (admin and token):
        print("Fără trimitere în Telegram (dry-run sau lipsește tokenul/admin_chat_id).")
        return
    cap = (f"📘 <b>Buletin Informativ: {E(cfg['titlu'])}</b> · {E(label)} (uz intern, ciornă)\n"
           f"{len(analiza.get('subiecte', []))} subiecte, {len(uniq)} materiale. Citiți fișa de verificare de mai jos.")
    ok = trimite_document(token, admin, base + ".pdf", cap)
    tg = m.Telegram(token, admin, False, os.path.join(HERE, "outbox"))
    for piece in m.split_blocks("\n".join(ver), m.TG_LIMIT - 50):
        tg.send(piece)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
