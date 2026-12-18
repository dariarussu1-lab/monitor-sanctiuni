#!/usr/bin/env python3
"""Verificarea cronologiilor (biografiile de pe site, site/continut/biografii.json) — 18.12.2026.

Găsește greșelile de logică de tipul celei de la fișa 51 (Gavrilov: „Sancționat” la decretul care l-a scos de pe listă):
  - dată imposibilă (31.02, luna 13) sau în viitor;
  - eveniment înainte de nașterea persoanei;
  - „Sancționat de X” după o excludere de pe lista lui X, fără să scrie că a fost inclus din nou;
  - aceeași desemnare de două ori în aceeași zi;
  - texte rămase în engleză / japoneză / franceză din listele oficiale.
Rulează la fiecare PR (workflow „verificare”): dacă găsește o problemă, verificarea e roșie și PR-ul nu se îmbină automat.
Pe site (build.py) problemele doar se afișează în jurnal, ca site-ul și știrile să se actualizeze în continuare.
Excepțiile confirmate de utilizatoare: analiza/cronologii_exceptii.json ({"id": ["text de început al evenimentului", ...]}).

  python3 analiza/verifica_cronologii.py            # cod 1 dacă sunt probleme
  python3 analiza/verifica_cronologii.py --avertizare  # doar afișează (cod 0)
"""
import datetime as dt
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXCL = re.compile(r"\b(scos|scoate|scoasă|eliminat|exclu\w*|ridic\w*)\b[^.]{0,50}?(de pe list|sancțiun)|\bdelist", re.I)
REINCL = re.compile(r"\b(din nou|reinclus|reaplic|reintrodu|readus)", re.I)
SANC = re.compile(r"^Sancționat(?:ă|\(ă\))? de ([^;(.]+)")
STRAIN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|National Security and Defense Council|Directorate.General|Council of the European Union|"
                    r"Global Affairs|Ministry of|Department of|Federal Public Service|Direction Générale|Principauté|\bdu \d{2}/\d{2}/\d{4}|Ordinance of")
JURIS = {"ucrain": "Ucraina", "ukrain": "Ucraina", "cnsa": "Ucraina", "uniunea european": "UE", "ue": "UE", "sua": "SUA", "ofac": "SUA",
         "regatul unit": "Regatul Unit", "canada": "Canada"}


def data_exacta(d):
    m = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", d or "")
    if not m:
        return None, False
    try:
        return dt.date(int(m[3]), int(m[2]), int(m[1])), True
    except ValueError:
        return None, True  # are formă de dată, dar e imposibilă


def an(d):
    m = re.search(r"\b(1[89]\d\d|20\d\d)\b", d or "")
    return int(m[1]) if m else None


def juris(text):
    t = (text or "").lower()
    for k, v in JURIS.items():
        if re.search(r"\b" + re.escape(k), t):
            return v
    return None


def nasteri():
    out = {}
    for f in glob.glob(os.path.join(ROOT, "data", "persons", "*.json")):
        try:
            p = json.load(open(f, encoding="utf-8"))
        except ValueError:
            continue
        d, _ = data_exacta(p.get("birth_date") or "")
        if d and p.get("id"):
            out[p["id"]] = d
    return out


def verifica(bio, nast, exceptii, azi=None):
    azi = azi or dt.date.today()
    probleme = []
    for pid, evs in sorted(bio.items()):
        ok = tuple(exceptii.get(pid, []))
        excluderi, vazute = {}, set()
        def p(e, msg):
            if not e["text"].startswith(ok) if ok else True:
                probleme.append(f"{pid} | {e.get('data') or '—'} | {msg} | {e['text'][:110]}")
        for e in evs:
            d, forma = data_exacta(e.get("data"))
            if forma and not d:
                p(e, "dată imposibilă")
            if d and d > azi:
                p(e, "dată în viitor")
            nb = nast.get(pid)
            if nb and ((d and d < nb) or (not d and an(e.get("data")) and an(e.get("data")) < nb.year)):
                p(e, f"înainte de naștere ({nb:%d.%m.%Y})")
            if STRAIN.search(e.get("text", "")):
                p(e, "text rămas în engleză/japoneză/franceză")
            m = SANC.match(e.get("text", ""))
            if m and d:
                k = (d, m[1].strip())
                if k in vazute:
                    p(e, "aceeași desemnare de două ori în aceeași zi")
                vazute.add(k)
            if d and EXCL.search(e.get("text", "")):
                j = juris(e["text"])
                if j:
                    excluderi.setdefault(j, []).append(d)
        for e in evs:  # „Sancționat de X” după o excludere de pe lista lui X
            m = SANC.match(e.get("text", ""))
            d, _ = data_exacta(e.get("data"))
            if m and d and not REINCL.search(e["text"]):
                j = juris(m[1])
                if j and any(x <= d for x in excluderi.get(j, [])):
                    p(e, f"„Sancționat” după excluderea de pe lista ({j}) din "
                         + min(x for x in excluderi[j] if x <= d).strftime("%d.%m.%Y"))
    return probleme


def main():
    bio = json.load(open(os.path.join(ROOT, "site", "continut", "biografii.json"), encoding="utf-8"))
    fx = os.path.join(ROOT, "analiza", "cronologii_exceptii.json")
    exceptii = json.load(open(fx, encoding="utf-8")) if os.path.exists(fx) else {}
    pr = verifica(bio, nasteri(), exceptii)
    if not pr:
        print("Cronologii: nicio problemă găsită.")
        return 0
    print(f"Cronologii: {len(pr)} probleme de verificat:")
    for x in pr:
        print("  - " + x)
    return 0 if "--avertizare" in sys.argv else 1


if __name__ == "__main__":
    sys.exit(main())
