"""Test pentru analiza/verifica_cronologii.py (date fictive, nu atinge datele reale)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "analiza"))
import verifica_cronologii as vc  # noqa: E402

AZI = dt.date(2026, 12, 18)
bio = {
    "51-x": [  # cazul Gavrilov dinainte de 18.12.2026
        {"data": "16.09.2015", "text": "Sancționat de Ucraina (CNSA) (549/2015); la propunerea: National Security and Defense Council."},
        {"data": "27.05.2016", "text": "Sancționat de Ucraina (CNSA) (224/2016)."},
        {"data": "27.05.2016", "text": "Președintele Ucrainei a scos jurnalistul de pe lista sancțiunilor, împreună cu alți 29."},
        {"data": "15.05.2017", "text": "Sancționat de Ucraina (CNSA) (133/2017)."},
    ],
    "02-y": [
        {"data": "31.02.2020", "text": "Eveniment."},
        {"data": "01.01.2030", "text": "Eveniment din viitor."},
        {"data": "1970", "text": "Ceva înainte de naștere."},
        {"data": "09.12.2014", "text": "Sancționat de Japonia; autoritatea: 財務省"},
    ],
    "03-z": [  # corect: exclus, apoi inclus din nou
        {"data": "01.01.2020", "text": "Sancționat de Canada."},
        {"data": "01.01.2021", "text": "Canada îl scoate de pe lista de sancțiuni."},
        {"data": "01.01.2022", "text": "Sancționat de Canada din nou, prin regulamentul nou."},
        {"data": "mai 2023", "text": "Eveniment cu dată în cuvinte."},
    ],
}
nast = {"02-y": dt.date(1980, 1, 1)}
pr = vc.verifica(bio, nast, {}, AZI)
txt = "\n".join(pr)
ok = True
def are(cond, msg):
    global ok
    print(("✓ " if cond else "✗ ") + msg)
    ok = ok and cond
are(sum("„Sancționat” după excluderea" in x and x.startswith("51-x") for x in pr) == 2, "Gavrilov: 224/2016 și 133/2017 după excludere")
are(any("51-x" in x and "engleză" in x for x in pr), "text în engleză semnalat")
are("dată imposibilă" in txt and "dată în viitor" in txt, "dată imposibilă și din viitor")
are(any("înainte de naștere" in x for x in pr), "eveniment înainte de naștere")
are(any("02-y" in x and "japoneză" in x for x in pr), "text în japoneză semnalat")
are(not any(x.startswith("03-z") for x in pr), "excludere urmată de includere „din nou” = corect")
pr2 = vc.verifica(bio, nast, {"51-x": ["Sancționat de Ucraina (CNSA) (224", "Sancționat de Ucraina (CNSA) (133", "Sancționat de Ucraina (CNSA) (549"]}, AZI)
are(not any(x.startswith("51-x") for x in pr2), "excepțiile confirmate nu se mai semnalează")
sys.exit(0 if ok else 1)
