"""Teste offline pentru verificarea automată a buletinului lunar (fără Claude, fără PDF)."""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import buletin as b  # noqa: E402

fail = 0


def check(what, ok):
    global fail
    fail += not ok
    print(("✓ " if ok else "✗ ") + what)


uniq = [{"titlu": "Procurorii cer 25 de ani pentru Plahotniuc", "data": "2026-11-16", "link": "https://a.md/1"},
        {"titlu": "Doi ani de pușcărie cu executare pentru fosta lideră din Telenești", "data": "2026-12-04", "link": "https://b.md/2"},
        {"titlu": "Hotărârea CC privind Partidul „Șor”, publicată", "data": "2026-12-03", "link": "https://c.md/3"}]


def probleme(puncte, cal=None):
    a = {"subiecte": [{"titlu": "T", "puncte": puncte, "surse": [1]}], "pe_scurt": [], "evaluare": [],
         "calendar": cal or []}
    return b.verifica(a, uniq, dt.date(2026, 12, 31))


check("cifră din sursă trece", not probleme(["Procurorii cer 25 de ani {1}."]))
check("cifră inventată e semnalată", any("cifre" in p for p in probleme(["Procurorii cer 30 de ani {1}."])))
check("trimitere inexistentă", any("inexistentă" in p for p in probleme(["Ceva s-a întâmplat {9}."])))
check("frază lungă fără sursă", any("fără sursă" in p for p in probleme(["Ilan Șor controlează toată rețeaua din umbră."])))
check("„condamnat” cu sursă „pușcărie” trece", not probleme(["Fosta lideră a fost condamnată {2}."]))
check("„condamnat” fără sursă de condamnare", any("condamn" in p for p in probleme(["Plahotniuc a fost condamnat {1}."])))
check("dizolvare + definitiv", any("dizolvare" in p for p in probleme(["Partidul a fost dizolvat definitiv {3}."])))
check("calificare interzisă", any("calificare" in p for p in probleme(["Șor este un infractor {1}."])))
check("organizație criminală nu e calificare", not probleme(["SUA au declarat rețeaua organizație criminală transnațională {1}."]))
check("citat cu punct rămâne o frază", not probleme(["El a spus: „Nu cer privilegii. Cer verificare” {1}."]))
check("calendar trecut scos", any("Calendar" in p for p in probleme([], [{"data": "2026-12-09", "eveniment": "x", "surse": []}])))
# 02.01.2027: erorile din buletinul pe decembrie nu se mai admit
A = {"subiecte": [{"titlu": "t", "puncte": [
    "Afacerea de familie a intrat sub sancțiuni {1}. Materialul este asociat în monitorizare Alinei Samson.",
    "Fosta lideră a fost condamnată la închisoare. Potrivit acuzării, banii au fost confiscați {2}.",
    "Decizia de dizolvare a Partidului «Șansă» rămâne în vigoare. Materialul menționează nereguli {3}.",
    "Lungu invocă o decizie a Curții {1}. Conținutul hotărârii nu este redat în materialele disponibile.",
    "Ilan Șor controlează toată rețeaua din umbră."]}]}
scoase = b.curata(A)
P = A["subiecte"][0]["puncte"]
check("observația „asociat în monitorizare” e scoasă", not any("monitorizare" in p for p in P))
check("„nu este redat în materialele disponibile” e scos", not any("materialele disponibile" in p for p in P))
check("statutul dizolvării („rămâne în vigoare”) e scos", not any("în vigoare" in p for p in P))
check("„Materialul menționează” devine „Presa semnalează”", any(p.startswith("Presa semnalează nereguli {3}") for p in P))
check("prima propoziție primește trimiterea următoarei", "Fosta lideră a fost condamnată la închisoare {2}." in P[1])
check("propoziția fără nicio trimitere e scoasă", not any("din umbră" in p for p in P))
check("după curățare nu mai rămân fraze fără sursă sau observații",
      not any("fără sursă" in x or "observație" in x for x in b.verifica(A, uniq, dt.date(2026, 12, 31))))
# 02.01.2027: gramatică și aspect
check("fără spațiu înaintea punctului după scoaterea trimiterilor", b.fara_refs("pachet britanic {3}. Apoi {1, 2}, restul.") == "pachet britanic. Apoi, restul.")
check("capitolele se numerotează fără goluri", b.cap("VII. CALENDAR ȘI PUNCTE DESCHISE", 6) == "VI. CALENDAR ȘI PUNCTE DESCHISE")
B = {"sinteza": "Ceva s-a întâmplat {1}. Conținutul hotărârii nu este confirmat în materialele disponibile.",
     "evaluare": [{"text": "Judecata. Până la acel moment, conținutul nu este redat în materialele disponibile."}],
     "pe_scurt": [], "subiecte": [], "puncte_deschise": ["Ce urmează?"]}
b.curata(B)
check("observațiile despre materiale ies și din sinteză și evaluare",
      "materialele" not in B["sinteza"] and "materialele" not in B["evaluare"][0]["text"])
check("titlu Telegram tăiat primește „…”", b.titlu_lista({"titlu": "Ei bine, și cu fostul bașcan Evghenia Guțul autoritățile centrale au colaborat destul de const", "tg": True}, {}).endswith("destul de…"))
sys.exit(1 if fail else 0)
