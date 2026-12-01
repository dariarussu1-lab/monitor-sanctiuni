"""Teste offline pentru recunoașterea numelor, propunerile de persoane noi și ciorna sumarului.
Rulează în folderul temporar dat de MONITOR_DATA (vezi run_tests.sh)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import monitor as m  # noqa: E402

persons = json.load(open(os.path.join(os.path.dirname(HERE), "persons.json"), encoding="utf-8"))
mt = m.Matcher(persons)
fail = 0


def check(what, got, want):
    global fail
    ok = got == want
    fail += not ok
    print(("✓ " if ok else "✗ ") + what + ("" if ok else f": am primit {got}, așteptam {want}"))


# 1. nume de familie singure și forme declinate
for title, want in [("Plahotniuc, condamnat la 25 de ani", [17]), ("Guțul cere grațiere", [5]),
                    ("Irinei Vlah i s-a interzis", [7]), ("Суд над Плахотнюком", [17]),
                    ("Адвокаты Илана Шора", [1]), ("Victor Petrov a spus", []),
                    ("Victor Petrov la Comrat", [19]), ("Furtună puternică la Chișinău", []),
                    ("Vlah a vorbit despre economie", [])]:
    check(f"știre „{title}”", mt.in_text(title), want)
for title, want in [("Rothenburg ob der Tauber, orașul bavarez cu o casă strâmbă, în topul Travel + Leisure", []),
                    ("Алина Жук возглавила отдел образования Октябрьского района Гродно", []),
                    ("Alexei Lungu a câștigat maratonul de la Iași", []),
                    ("Гуцульская свадьба: гуцул из Карпат", []),
                    ("Tauber, audiată la Curtea de Apel", [6]),
                    ("Alexei Lungu, reținut de CNA la Chișinău", [14])]:
    check(f"context Moldova „{title[:45]}”", mt.in_text(title), want)
check("lista de sancțiuni nu folosește numele de familie singur", mt.in_name("SHOR, David"), [])
check("lista de sancțiuni: Ilan Shor", mt.in_name("SHOR, Ilan"), [1])

# 2. extragerea numelor: fără funcții (procuror, judecător...) și fără sancționați declinați
names = m.extract_names("Procurorul Ion Munteanu cere confiscarea averii Marinei Tauber; judecătoarea Ana Popescu a decis")
check("procurorul și judecătoarea nu devin candidați", [n for n in names if not mt.in_text(n)], [])

# 3. propunere, nu adăugare automată; aprobare manuală
os.makedirs(m.DATA, exist_ok=True)
state = {"candidates": {}}
for i, outlet in enumerate(["ZdG", "RISE", "TV8"]):
    it = {"title": f"Ion Rusu, acuzat de finanțare ilegală alături de Ilan Șor ({i}) - {outlet}",
          "summary": "", "link": f"https://ex.md/{i}", "outlet": outlet}
    m.observe_candidates(state, it, [1], mt, None)
new = m.promote_candidates(state, mt, {"auto_monitor": {"enabled": True}})
auto = m.load_auto()
check("candidatul e doar propus", ([p["name"] for p in new], auto["persoane"]), (["Ion Rusu"], []))
auto["aprobate"].append("Ion Rusu")
moved = m.apply_approvals(auto)
check("după aprobare intră în monitorizare", ([p["name"] for p in auto["persoane"]], auto["propuse"]), (["Ion Rusu"], []))

# 4. ciorna sumarului merge în chatul de administrare și se publică o singură dată
class FakeTG:
    def __init__(self):
        self.sent = []

    def send(self, text, image_url=None):
        self.sent.append(text)
        return True


chan, admin = FakeTG(), FakeTG()
m.monthly_report("2026-11", mt, {}, {"footer": "test"}, chan, backfill=False, admin=admin)
check("ciorna nu ajunge în canal", (len(chan.sent), len(admin.sent) >= 2), (0, True))
m.publish_draft(chan)
check("publicarea trimite ciorna în canal", len(chan.sent) >= 1, True)
n = len(chan.sent)
m.publish_draft(chan)
check("a doua publicare nu o mai retrimite", len(chan.sent), n)

# 5. sumarul unei perioade nu se publică de două ori
admin2 = FakeTG()
m.monthly_report("2026-11", mt, {}, {"footer": "test"}, chan, backfill=False, admin=admin2)
check("ciorna nouă avertizează că perioada e deja publicată", "deja publicat" in admin2.sent[0], True)
n = len(chan.sent)
m.publish_draft(chan)
check("perioada deja publicată nu se retrimite", len(chan.sent), n)
m.publish_draft(chan, force=True)
check("cu „din nou” se retrimite", len(chan.sent) > n, True)

# 6. alerta de eroare: o dată, apoi „și-a revenit”
st = {}
a1 = m.error_alerts(st, ["⚠ UE · Lista: eroare", "✓ OFAC: ok"])
a2 = m.error_alerts(st, ["⚠ UE · Lista: eroare", "✓ OFAC: ok"])
a3 = m.error_alerts(st, ["✓ UE · Lista: 33 relevante"])
check("alerta apare o singură dată", (bool(a1), a2), (True, ""))
check("se anunță revenirea", "din nou" in a3, True)

# 7. linkurile Google din dosare sunt reparate
os.makedirs(os.path.join(m.DATA, "mentiuni"), exist_ok=True)
m.save_json(os.path.join(m.DATA, "mentiuni", "99-test.json"),
            [{"data": "2026-11-05", "tip": "stire", "titlu": "T", "link": "https://news.google.com/rss/articles/ABC",
              "publicatie": "ZdG", "sursa_primara": [], "persoane": ["Test"]}])
m.google_news_url = lambda u, timeout=15: "https://www.zdg.md/articol-real"
m.find_primary = lambda u, timeout=20: []
fixed, tried = m.repair_links(10)
lst = m.load_json(os.path.join(m.DATA, "mentiuni", "99-test.json"), [])
check("linkul Google e înlocuit cu articolul", (fixed, lst[0]["link"]), (1, "https://www.zdg.md/articol-real"))

# 8. același eveniment din surse diferite și în altă limbă apare o singură dată
import datetime as dt  # noqa: E402
m.set_name_tokens(persons)
titluri = [
    "Lozovan, Nesterovschi și Pînzari s-ar afla în continuare în regiunea transnistreană, afirmă ministra Afacerilor Interne - Realitatea.md",
    "Lozovan, Nesterovschi și Pînzari, în stînga Nistrului: Precizările ministrei de Interne - noi.md",
    "Лозован, Нестеровский и Пынзарь находятся на левом берегу Днестра: разъяснения министра внутренних дел - noi.md",
    "Conferință de presă | Irina Vlah - ipn.md",
    "Пресс-конференция | Ирина Влах - ipn.md",
    "Fostul premier moldovean Iurie Leancă a fost condamnat la 6 ani de închisoare în beneficiul lui Şor şi Plahotniuc - News.ro",
    "Iurie Leancă, de la parteneriatul cu Victor Ponta la relația cu Plahotniuc. Fostul premier moldovean, condamnat la șase ani de închisoare - PRESShub",
    "Alegerile din UTA Găgăuzia: Hai, Alexandre, lasă-te de Șor, de Dodon, de Kremlin - Observatorul de Nord",
]
st, pastrate = {}, 0
for i, t in enumerate(titluri):
    it = {"title": t, "link": f"https://ex.md/e{i}", "outlet": m.source_outlet(t)}
    pub = dt.datetime(2026, 12, 1, 10, tzinfo=dt.timezone.utc)
    hits = mt.in_text(t)
    if m.find_duplicate(st, it, pub, hits=hits) is None:
        m.remember_news(st, it, hits, pub)
        pastrate += 1
check("8 titluri despre 4 evenimente → 4 știri", pastrate, 4)

print("TOATE TESTELE AU TRECUT" if not fail else f"{fail} TESTE AU EȘUAT")
sys.exit(1 if fail else 0)
