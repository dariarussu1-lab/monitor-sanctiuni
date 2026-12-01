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

print("TOATE TESTELE AU TRECUT" if not fail else f"{fail} TESTE AU EȘUAT")
sys.exit(1 if fail else 0)
