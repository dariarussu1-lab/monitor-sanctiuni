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

# 9. propuneri: perechi despărțite de semne de punctuație nu sunt nume
for t, want in [("(video) Spatari: „Datoria de stat o vor plăti.” Chicu: „Cui îi citești lecții?", []),
                ("Alegerile din UTA Găgăuzia: Hai, Alexandre, lasă-te de Șor", []),
                ("Iurie Leancă, de la parteneriatul cu Victor Ponta", ["Iurie Leancă", "Victor Ponta"])]:
    check(f"nume extrase din „{t[:40]}”", m.extract_names(t), want)

# 10. alerte de sănătate: rulări ratate și cheia cron-job.org
m.TZ = m.ZoneInfo("Europe/Chisinau")
now = dt.datetime(2027, 1, 4, 10, tzinfo=dt.timezone.utc)
st = {"last_run": (now - dt.timedelta(hours=20)).isoformat()}
msgs = m.health_alerts(st, {"cron_key_expires": "2027-01-11"}, now)
check("rulări ratate + cheia expiră peste 7 zile → 2 mesaje", (len(msgs), "ratate" in msgs[0], "7 zile" in msgs[1]),
      (2, True, True))
check("același mesaj despre cheie nu se repetă în aceeași zi",
      m.health_alerts(st, {"cron_key_expires": "2027-01-11"}, now + dt.timedelta(hours=5)), [])
check("fără alertă la 8 zile înainte", m.health_alerts({}, {"cron_key_expires": "2027-01-11"},
                                                         dt.datetime(2027, 1, 3, 10, tzinfo=dt.timezone.utc)), [])

# 11. linkurile reparate ajung și în sumare; fișa de verificare a ciornei
links = m.repaired_links()
g = next(iter(links), None)
check("harta linkurilor reparate", links.get(g), "https://www.zdg.md/articol-real")
check("linkul Google din sumar e înlocuit", m.swap_links(f'<a href="{g}">ZdG</a>', links),
      '<a href="https://www.zdg.md/articol-real">ZdG</a>')
uniq = [{"titlu": "CJUE a respins recursul lui Plahotniuc - ZdG", "link": "https://zdg.md/a"}]
chk = m.draft_check({"sinteza": "x {1}", "teme": [{"titlu": "Plahotniuc", "text": "Curtea a decis {1}. Sancțiunile au fost anulate."}]}, uniq)
check("ciorna: titlul citat și fraza fără sursă apar la verificare",
      ("CJUE a respins recursul" in chk, "Sancțiunile au fost anulate." in chk), (True, True))

# 12. aceeași știre în română și rusă (și același subiect din altă publicație) = o singură știre; iconițe pe subiect
titluri = [
    "Irina Vlah își va prezenta în localitățile din țară cartea despre activitatea sa politică - ipn.md",
    "Ирина Влах представит в населённых пунктах страны книгу о своей политической деятельности - ipn.md",
    "(video) Irina Vlah, lidera Partidului Republican „Inima Moldovei”, a lansat cartea „Direct în Inimă”: A venit timpul să vă povestesc totul - Unimedia",
    "Marea Britanie anunță un nou pachet de sancțiuni împotriva Rusiei. Pe listă, o entitate asociată cu compania A7 a lui Șor - ipn.md",
    "Irina Vlah a vorbit despre alegerile din Găgăuzia - Nokta",
]
st, pastrate = {}, []
for i, t in enumerate(titluri):
    it = {"title": t, "link": f"https://ex.md/v{i}", "outlet": m.source_outlet(t)}
    hits = mt.in_text(t)
    if m.find_duplicate(st, it, dt.datetime(2026, 12, 2, 8 + i, tzinfo=dt.timezone.utc), hits=hits) is None:
        m.remember_news(st, it, hits, dt.datetime(2026, 12, 2, 8 + i, tzinfo=dt.timezone.utc))
        pastrate.append(i)
check("cartea Irinei Vlah (RO, RU, Unimedia) = o știre; sancțiunile UK și alegerile rămân separate", pastrate, [0, 3, 4])
check("titlurile românești trec înaintea celor rusești", m.is_cyrillic(titluri[1]), True)
check("iconițe: Marea Britanie, carte, alegeri, implicit",
      [m.news_icon(titluri[3]), m.news_icon(titluri[0]), m.news_icon(titluri[4]), m.news_icon("Ilan Șor - Nokta")],
      ["🇬🇧", "📖", "🗳", "👤"])

# 13. un flux RSS căzut 3 rulări la rând devine alertă; își revine → „funcționează din nou”
src = {"key": "gnews-ro", "label": "Știri (RO)"}
st = {"rss:gnews-ro": {"feed_errors": {"https://news.google.com/rss/search?q=%22Ilan+Sor%22&hl=ro": 3}}}
r1 = m.feed_health(src, st)
check("flux căzut de 3 rulări → alertă", (r1.startswith("⚠"), '"Ilan Sor"' in r1), (True, True))
st2 = {"source_errors": {}}
m.error_alerts(st2, [r1])
st["rss:gnews-ro"]["feed_errors"] = {}
check("fluxul își revine → mesaj de revenire", "din nou" in m.error_alerts(st2, [m.feed_health(src, st)]), True)
check("flux căzut o singură dată → fără alertă",
      m.feed_health(src, {"rss:gnews-ro": {"feed_errors": {"https://x.md/rss": 1}}}).startswith("✓"), True)

# 15. Telegram: postarea despre un eveniment deja găsit în presă (și invers) nu se repetă
st = {}
web = {"title": "Lozovan, Nesterovschi și Pînzari s-ar afla în regiunea transnistreană, afirmă ministra de Interne - Realitatea.md",
       "link": "https://ex.md/w1", "outlet": "Realitatea.md"}
pub = dt.datetime(2026, 12, 1, 10, tzinfo=dt.timezone.utc)
m.remember_news(st, web, mt.in_text(web["title"]), pub)
tgp = m.parse_tg(("<html><head><meta property=\"og:title\" content=\"NewsMaker\"></head>"
                  "<div data-post=\"newsmakerlive/9\"><div class=\"tgme_widget_message_text js-message_text\" dir=\"auto\">"
                  "Лозован, Нестеровский и Пынзарь находятся в Приднестровье, заявила министр внутренних дел<br/>Подробнее на сайте.</div>"
                  "<time datetime=\"2026-12-01T12:00:00+00:00\"></time></div></html>").encode(), "newsmakerlive")
check("postarea Telegram citită corect", (len(tgp), tgp[0]["link"], tgp[0]["outlet"]), (1, "https://t.me/newsmakerlive/9", "Telegram · NewsMaker"))
check("Telegram + presă despre același eveniment → o singură știre",
      m.find_duplicate(st, tgp[0], m.parse_date(tgp[0]["date"]), hits=mt.in_text(tgp[0]["title"])) is not None, True)
check("handle din adresa canalului", (m.tg_handle("https://t.me/ilanshor"), m.tg_handle("https://t.me/+abc")), ("ilanshor", None))

# 16. Telegram: descoperirea automată a canalelor și marcajul „neverificat”
pg = ('<div data-post="a_canal/5"><a class="tgme_widget_message_forwarded_from_name" href="https://t.me/canal_sursa/77">Sursa</a>'
      '<div class="tgme_widget_message_text js-message_text" dir="auto">Ilan Șor, despre noile sancțiuni, scrie @alt_canal; '
      'vezi și <a href="https://t.me/al_treilea">aici</a> și @stirile_bot</div><time datetime="2026-12-01T12:00:00+00:00"></time></div>').encode()
it = m.parse_tg(pg, "a_canal")[0]
check("canalele citate de postare", it["refs"], ["al_treilea", "alt_canal", "canal_sursa", "stirile_bot"])
st = {}
m.tg_discover(st, [it], known={"alt_canal"})
check("rezerva nu ia canalele cunoscute și boții", sorted(st["tg_pool"]), ["al_treilea", "canal_sursa"])
st["tg_pool"]["al_treilea"].update(hits=2, crawls=3, last="2026-12-02T00:00:00+00:00")
st["tg_pool"]["mort"] = {"ch": "mort", "refs": 9, "crawls": 1, "hits": 0, "fail": 3, "last": ""}
st["tg_pool"]["gol"] = {"ch": "gol", "refs": 9, "crawls": 6, "hits": 0, "fail": 0, "last": "2026-12-02T00:00:00+00:00"}
check("ordinea citirii: cele cu știri întâi, fără cele moarte sau goale recent",
      [e["ch"] for e in m.tg_pick(st, 10, now=dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc))], ["al_treilea", "canal_sursa"])
ev = {"item": dict(it, pub="2026-12-01T12:00:00+00:00"), "persons": mt.in_text(it["title"]), "rec": {}}
check("postarea Telegram e marcată (neverificat)", "(neverificat)" in m.fmt_news(ev, mt), True)

# 17. persoană aprobată ulterior (n = „A01”, text) alături de cele din registru (n = număr): fără eroare la sortare
mx = m.Matcher([{"n": 1, "id": "01-ilan-sor", "name": "Ilan Șor", "variants": ["Ilan Șor"], "surnames": []},
                {"n": "A01", "id": "A01-iurie-leanca", "name": "Iurie Leancă", "variants": ["Iurie Leancă"], "surnames": []}])
check("Șor și Leancă în același titlu", mx.in_text("Iurie Leancă, condamnat în dosarul aeroportului în beneficiul lui Ilan Șor"), [1, "A01"])
check("lista de sancțiuni cu ambele nume", sorted({n for nm in ["Ilan Șor", "Iurie Leancă"] for n in mx.in_name(nm)}, key=m.nkey), [1, "A01"])

print("TOATE TESTELE AU TRECUT" if not fail else f"{fail} TESTE AU EȘUAT")
sys.exit(1 if fail else 0)
