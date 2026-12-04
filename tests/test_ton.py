"""Teste offline pentru tonul știrilor (site/ton.py) și învățarea din corectări (site/ton_invata.py)."""
import json
import os
import sys
import tempfile

D = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(D, "..", "site"))
import ton  # noqa: E402
import ton_invata as ti  # noqa: E402

T = tempfile.mkdtemp()
ti.F_MANUAL, ti.F_AI, ti.F_INV, ti.F_ET = (os.path.join(T, f) for f in ("ton_manual.json", "ton_ai.json", "ton_invatat.json", "etichete.json"))
with open(ti.F_ET, "w") as fh:
    json.dump({"subiecte": ["Politic", "Alegeri"], "narative": ["Narativ anti-UE"]}, fh)

# 1. ordinea: corectarea ta > Claude > cuvinte-cheie
with open(ti.F_MANUAL, "w") as fh:
    json.dump({"_cum": "x", "L1": "pozitiv", "L2": {"ton": "neutru"}}, fh)
with open(ti.F_AI, "w") as fh:
    json.dump({"_exemple": "a", "L1": {"ton": "neg", "incredere": 0.9}, "L3": {"ton": "poz", "incredere": 0.4}}, fh)
ton.incarca_manual(T)
assert ton.ton_det({"link": "L1", "titlu": "a fost reținut"})[::2] == ("poz", "m")
assert ton.ton_det({"link": "L3", "titlu": "a fost reținut"})[::2] == ("poz", "a")
assert ton.ton_det({"link": "X", "titlu": "nimic", "_alte": [{"link": "L2"}]})[::2] == ("neu", "m")
assert ton.ton_det({"link": "X", "titlu": "Șor a fost reținut"})[::2] == ("neg", "k")
assert abs(ton.incredere({"link": "L3"}) - 0.4) < 1e-9 and ton.incredere({"link": "L1"}) == 1.0

# 2. corectări din issue: doar linkuri cunoscute; „auto” șterge corectarea
ev = os.path.join(T, "ev.json")
with open(ev, "w") as fh:
    json.dump({"issue": {"body": 'x\n```json\n[{"link":"A1","ton":"negativ"},{"link":"NU","ton":"pozitiv"},{"link":"L1","ton":"auto"}]\n```'}}, fh)
cor = ti.corectări_din_issue(ev)
art = {"A1": {"titlu": "Miss Moldova a învins", "persoane": ["X"], "data": "2026-12-01", "publicatie": "p", "original": ""}}
ap, nec = ti.aplica_corecturi(cor, art, 70)
m = json.load(open(ti.F_MANUAL))
assert m["A1"]["ton"] == "negativ" and m["A1"]["issue"] == 70 and "L1" not in m and nec == ["NU"], m

# 3. expresii învățate: prudente — cel puțin 3 știri (4 pentru un cuvânt), 3 zile, 2 persoane diferite, fără cuvinte generice
titluri = ["Concurs de frumusețe: Miss Moldova a fost arestată în inimile tuturor",
           "Alt concurs de frumusețe, aceeași poveste: a fost arestată în inimile publicului",
           "Concurs de frumusețe la Bălți, arestată în glumă",
           "Încă un concurs de frumusețe: arestată în inimile juriului"]
ex = [{"link": "E%d" % i, "ton": "neu", "titlu": t, "persoane": ["P%d" % (i % 2)], "corectat": ""} for i, t in enumerate(titluri)]
m = {e["link"]: {"ton": "neutru", "titlu": e["titlu"], "data": "2026-12-0%d" % (i + 1)} for i, e in enumerate(ex)}
with open(ti.F_MANUAL, "w") as fh:
    json.dump(m, fh)
inv = ti.invata_expresii(ex)
assert any("frumusete" in e["expresie"] for e in inv["neu"]), inv
# aceeași poveste despre o singură persoană (licitația bunurilor lui Șor) nu învață „scoase”, „milioane”, „bunuri imobile”
sor = ["Bunuri imobile ale lui Șor scoase la licitație, 31,5 milioane de lei",
       "Apartamentele lui Șor, scoase la vânzare pentru 31,5 milioane",
       "Bunuri imobile ale lui Șor scoase la licitație în decembrie",
       "Moldova a scos la licitație proprietățile lui Șor: milioane de lei, bunuri imobile scoase la vânzare"]
ex = [{"link": "S%d" % i, "ton": "poz", "titlu": t, "persoane": ["Ilan Șor"], "corectat": ""} for i, t in enumerate(sor)]
with open(ti.F_MANUAL, "w") as fh:
    json.dump({e["link"]: {"ton": "pozitiv", "data": "2026-12-0%d" % (i + 1)} for i, e in enumerate(ex)}, fh)
inv = ti.invata_expresii(ex)
assert not (inv["poz"] or inv["neg"] or inv["neu"]), inv
ton.incarca_manual(T)
ton.INVATAT = {"neu": ["concurs de frumusete"], "neg": [], "poz": []}
assert ton.clasifica("Concurs de frumusețe: finalista arestată")[0] == "neu"
assert ton.clasifica("Șor a fost reținut, arestat și condamnat pentru fraude")[0] == "neg"
# 4. subiecte și narative: corectarea ta (fără ton) păstrează tonul automat; etichetele noi intră în liste
with open(ti.F_MANUAL, "w") as fh:
    json.dump({}, fh)
with open(ev, "w") as fh:
    json.dump({"issue": {"body": '```json\n[{"link":"A1","subiecte":["Politic"," Economie  nouă "],"narative":[]},'
                                 '{"link":"B1","ton":"pozitiv","narative":["Narativ anti-UE"]}]\n```'}}, fh)
cor = ti.corectări_din_issue(ev)
assert cor[0]["ton"] is None and cor[0]["subiecte"] == ["Politic", "Economie nouă"] and cor[0]["narative"] == [], cor
assert ti.etichete_noi(cor) == ["Economie nouă"] and "Economie nouă" in json.load(open(ti.F_ET))["subiecte"]
art["B1"] = dict(art["A1"], titlu="Alt titlu")
ti.aplica_corecturi(cor, art)
m = json.load(open(ti.F_MANUAL))
assert "ton" not in m["A1"] and m["A1"]["subiecte"] == ["Politic", "Economie nouă"] and m["B1"]["ton"] == "pozitiv", m
ton.incarca_manual(T)
assert ton.ton_det({"link": "A1", "titlu": "Șor a fost reținut"})[::2] == ("neg", "k")  # tonul rămâne automat
assert ton.etichete({"link": "A1"}) == (["Politic", "Economie nouă"], [], "m")
assert ton.etichete({"link": "Z", "_alte": [{"link": "L3"}]})[2] == ""
assert ti._potriveste(["politic", "Inexistent"], ["Politic", "Alegeri"]) == ["Politic"]
ex = ti.exemple(art)
assert any(e["link"] == "A1" and e["ton"] is None and e["subiecte"] for e in ex)
assert "Lista de narative: Narativ anti-UE" in ti._bloc_exemple(ex)
# 5. expresiile învățate se încarcă efectiv din ton_invatat.json (înainte nu se încărcau deloc)
with open(os.path.join(T, "ton_invatat.json"), "w") as fh:
    json.dump({"neg": [{"expresie": "schema de spalare", "exemple": 3}], "neu": [], "poz": []}, fh)
ton.incarca_manual(T)
assert ton.INVATAT["neg"] == ["schema de spalare"], ton.INVATAT
print("test_ton: OK")
