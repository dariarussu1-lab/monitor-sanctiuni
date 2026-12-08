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
sys.exit(1 if fail else 0)
