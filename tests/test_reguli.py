"""Teste offline pentru recunoașterea numelor, propunerile de persoane noi și ciorna sumarului.
Rulează în folderul temporar dat de MONITOR_DATA (vezi run_tests.sh)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import monitor as m  # noqa: E402
import datetime as _dtm  # noqa: E402
import types as _types  # noqa: E402


class _CeasFix(_dtm.datetime):
    """Ceas fix pentru teste: datele din exemple (01–07.12.2026) nu „expiră” odată cu trecerea zilelor
    (fereastra de 14 zile a deduplicării făcea testele să pice din 15.12.2026 și oprea publicarea)."""
    ACUM = _dtm.datetime(2026, 12, 8, 12, 0, tzinfo=_dtm.timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.ACUM.astimezone(tz) if tz else cls.ACUM.replace(tzinfo=None)

    @classmethod
    def utcnow(cls):
        return cls.ACUM.replace(tzinfo=None)


m.dt = _types.SimpleNamespace(**{k: getattr(_dtm, k) for k in dir(_dtm) if not k.startswith("__")})
m.dt.datetime = _CeasFix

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
mk_ = m.Matcher([{"n": 41, "id": "41-alexandr-kalinin", "name": "Alexandr Kalinin", "variants": ["Aleksandr Kalinin"],
                  "excluse_text": ["Aleksandr Olegovich Kalinin"]}])
check("lista de sancțiuni: omonimul Kalinin cu alt patronimic nu e luat", mk_.in_name("KALININ, Aleksandr Olegovich"), [])
check("lista de sancțiuni: Aleksandr Kalinin", mk_.in_name("Aleksandr Kalinin"), [41])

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

# 18. o rulare cu 18 noutăți (ca la 03.12, 17:18) încape într-un SINGUR mesaj Telegram
P, T = "2026-12-03T{}:00+00:00", "Telegram · "
rows = [  # (titlu, persoane, publicație, ora UTC, telegram?, proprietar canal)
    ("Cornelia Cozonac: „Șor cu toate schemele lui s-a mutat în Kârgâzstan”", [1], "Veridica.md", "08:55", 0, None),
    ("Neutralitatea nu se apără cu mâinile goale. Falsul Victoriei Furtună despre dronele Republicii Moldova", [9], "RFI", "10:24", 0, None),
    ("„Maia Sandu votează”: video publicat de Iurie Leancă despre concesionarea aeroportului", [1], "noi.md", "11:05", 0, None),
    ("Iurie Leancă, surprins la Beijing", [1], "Evenimentul Zilei", "21:34", 0, None),
    ("«Не получается? Ну так уйди». Ведущие nokta — о приговоре Лянкэ и цене премьерского кресла", [1], "nokta.md", "15:05", 0, None),
    ("Молдавия приучает граждан к отказу от государственности, заявила Таубер", [6], "Ритм Евразии", "12:30", 0, None),
    ("„MOLDOVA MARE” DUCE LUPTA PENTRU DREPTATE LA STRASBOURG! JUSTIȚIA CAPTURATĂ DIN ȚARĂ NU NE POATE ÎMPIEDICA SĂ OBȚINEM DREPTATEA!", [9], T + "furtuna", "14:12", 1, 9),
    ("В Молдове нашли идеального подрядчика для проектирования первой автомагистрали А8", [11], T + "buimistru", "11:38", 1, 11),
    ("Признавайтесь, кто не помолился?", [11], T + "buimistru", "13:10", 1, 11),
    ("Astăzi, de Ziua Internațională a Persoanelor cu Dizabilități, vreau să reamintesc câteva lucruri simple, dar foarte importante: fiecare om merită respect, grijă și posibilitatea de a fi auzit", [14, 1], T + "lungu", "13:51", 1, 14),
    ("Марина Таубер обвинила Санду и Гросу в попытках подорвать молдавскую государственность", [6], T + "Канал5", "12:15", 1, None),
    ("Фуртунэ предлагает объявить 2 декабря национальным праздником и ввести в школах предмет «История Молдовы»", [9], T + "Канал5", "12:38", 1, None),
    ("«Великая Молдова» заявила о регистрации жалобы против Республики Молдова в ЕСПЧ", [9], T + "Канал5", "14:45", 1, None),
    ("Лянкэ заметили в аэропорту Пекина", [1], T + "Salut Moldova", "10:01", 1, None),
    ("Astăzi este ziua de naștere a lui Vadim Grozavu, președintele partidului „Victorie”, din componența blocului „Victorie”!", [23], T + "Blocul Politic „Victorie” Политический блок «Победа»", "10:40", 1, None),
    ("Marina Tauber îi acuză pe Sandu și Grosu că subminează statalitatea Republicii Moldova", [6], T + "Canal5", "12:15", 1, None),
    ("„Moldova Mare” anunță înregistrarea unei cereri împotriva Republicii Moldova la CEDO", [9], T + "Canal5", "14:45", 1, None),
    ("Экс-депутат призвала усилить поддержку людей с инвалидностью в Молдове", [6], T + "Бельцы Сегодня", "13:26", 1, None),
]
evs = []
for i, (title, pers, outlet, hh, tgp, owner) in enumerate(rows):
    it = {"title": title, "link": f"https://example.org/{i}", "outlet": outlet, "pub": P.format(hh)}
    if tgp:
        it["tg"] = "canal"
    if owner:
        it["tg_owner"] = owner
    evs.append({"type": "news", "persons": pers, "item": it, "rec": {}})
for e in evs:
    e["text"] = m.fmt_news(e, mt)
head = "🔔 <b>Sancțiuni RM: 18 noutăți</b> · 03.12.2026 17:18"
foot = "\n\n<i>Mențiunea într-o sursă nu înseamnă confirmare. Persoanele fără condamnare definitivă sunt prezumate nevinovate.</i>"
msg = m.digest_message(evs, head, foot, mt)
check("18 noutăți într-un singur mesaj, sub limita Telegram", m.visible_len(msg) <= 4096, True)
check("postările Telegram rămân marcate (neverificat)", "neverificat" in msg, True)
check("nimic pierdut la 18 noutăți", "și încă" in msg, False)
with open(os.path.join(os.environ.get("MONITOR_OUTBOX", "/tmp"), "exemplu_18.html"), "w", encoding="utf-8") as f:
    f.write(msg)
big = m.digest_message(evs * 4, head, foot, mt)
check("72 de noutăți: tot un mesaj, cu „… și încă N”", (m.visible_len(big) <= 4096, "și încă" in big), (True, True))
st = {"recent_news": []}
a = {"title": "Марина Таубер обвинила Санду и Гросу", "link": "https://t.me/kanal5/1", "outlet": T + "Канал5", "tg": "kanal5"}
b = {"title": "Marina Tauber îi acuză pe Sandu și Grosu", "link": "https://t.me/canal5/1", "outlet": T + "Canal5", "tg": "canal5"}
c = {"title": "Tauber, despre altceva", "link": "https://t.me/altcanal/1", "outlet": T + "Alt canal", "tg": "altcanal"}
t0 = m.dt.datetime(2026, 12, 3, 12, 15, tzinfo=m.dt.timezone.utc)
m.remember_news(st, a, [6], t0)
check("Canal5 în română = Канал5 în rusă, la aceeași oră → o singură știre", m.find_duplicate(st, b, t0, hits=[6]) is not None, True)
check("alt canal, alt subiect → știre separată", m.find_duplicate(st, c, t0, hits=[6]) is None, True)

# 19. postările de pe Telegram intră în canal doar dacă sunt despre regimul de sancțiuni
for title, want in [("Astăzi, de Ziua Internațională a Persoanelor cu Dizabilități, vreau să reamintesc", False),
                    ("Astăzi este ziua de naștere a lui Vadim Grozavu", False),
                    ("В Молдове нашли идеального подрядчика для проектирования автомагистрали А8", False),
                    ("Марина Таубер обвинила Санду и Гросу в попытках подорвать молдавскую государственность", False),
                    ("Лянкэ заметили в аэропорту Пекина", False), ("Какая судьба у Молдовы", False),
                    ("«Великая Молдова» заявила о регистрации жалобы против Республики Молдова в ЕСПЧ", True),
                    ("Tauber: sancțiunile UE sunt politice", True), ("Суд продлил арест", True),
                    ("Uniunea Europeană a prelungit măsurile restrictive", True)]:
    check(f"despre sancțiuni? „{title[:45]}”", m.sanctions_related(title), want)

# 20. comportament care subminează interesul național (reper: Strategia națională de apărare, HP 319/2024)
for title, want in [("Марина Таубер обвинила Санду и Гросу в попытках подорвать молдавскую государственность", ["statalitate și identitate", "guvernare și parcurs european"]),
                    ("Фуртунэ предлагает ввести в школах предмет «История Молдовы»", ["statalitate și identitate", "propuneri și solicitări tendențioase"]),
                    ("Guțul cere Chișinăului să respecte autonomia Găgăuziei", ["separatism și autonomii"]),
                    ("Neutralitatea nu se apără cu mâinile goale", ["neutralitate, NATO, UE"]),
                    ("Astăzi este ziua de naștere a lui Vadim Grozavu", []),
                    ("Astăzi, de Ziua Internațională a Persoanelor cu Dizabilități", []),
                    ("В Молдове нашли идеального подрядчика для проектирования автомагистрали А8", [])]:
    check(f"interes național „{title[:45]}”", m.national_threats(title), want)
ev = {"item": {"title": "Таубер: режим Санду уничтожает государственность", "link": "https://t.me/x/1", "outlet": "Telegram · x",
               "tg": "x", "sna": m.national_threats("Таубер: режим Санду уничтожает государственность")}, "persons": [6], "rec": {}}
check("marcajul 🛡 NU mai apare în canal (07.12, doar pe site)", "🛡" in m.fmt_tg_line(ev, mt), False)

# 21. filtrul lărgit (03.12): propuneri tendențioase, asocierea cu partidul/blocul sancționat, critica guvernării
for title, want in [("Фуртунэ предлагает объявить 2 декабря национальным праздником и ввести в школах предмет «История Молдовы»", True),
                    ("Astăzi este ziua de naștere a lui Vadim Grozavu, președintele partidului „Victorie”, din componența blocului „Victorie”!", True),
                    ("Marina Tauber îi acuză pe Sandu și Grosu că subminează statalitatea Republicii Moldova", True),
                    ("Экс-депутат призвала усилить поддержку людей с инвалидностью в Молдове", False),
                    ("Astăzi, de Ziua Internațională a Persoanelor cu Dizabilități, vreau să reamintesc", False),
                    ("Признавайтесь, кто не помолился?", False)]:
    check(f"postare publicată? „{title[:45]}”", m.post_relevant(title), want)
check("Grozavu și blocul „Victorie” = asociere cu motivul sancțiunii",
      m.national_threats("Vadim Grozavu, președintele partidului „Victorie”, a cerut demisia guvernului"),
      ["asociere cu motivul sancțiunii", "guvernare și parcurs european"])

# 23. (03.12, analiza critică) fals pozitive găsite în dosarele reale
for title, want in [("Astăzi este ziua de naștere a lui Vadim Grozavu, președintele partidului „Victorie”", ["asociere cu motivul sancțiunii"]),
                    ("Поздравляем Марину Таубер с днем рождения! Партия «Победа»", ["asociere cu motivul sancțiunii"]),
                    ("La mulți ani, Guțul! Felicitări de la Comrat, Găgăuzia, și de la guvernul autonomiei", []),
                    ("С днем рождения, Гуцул! Желаем Гагаузии процветания", []),
                    ("Додон утверждает, что Плахотнюк нанял киллеров, чтобы удержаться у власти в 2019 году", []),
                    ("Таубер: власти Санду ведут страну к войне", ["guvernare și parcurs european"]),
                    ("Victoria Furtună acuză PAS că ar încerca să controleze alegerile din Găgăuzia", ["separatism și autonomii"])]:
    check(f"interes național „{title[:45]}”", m.national_threats(title), want)
for title, want in [("В чем дело? Гуцул ответила журналистам", False), ("Задержка рейса Кишинёв–Москва: Гуцул опоздала", False),
                    ("Сторонники заблокировали дорогу в Комрате", False), ("Rezultatul a fost instantaneu, spune Guțul", False),
                    ("Penalizare pentru clubul lui Plahotniuc", False), ("Restricții de circulație în centrul Chișinăului", False),
                    ("Procesul de integrare europeană, criticat de Tauber", False), ("Drumul spre Comrat, blocat de zăpadă", False),
                    ("Уголовное дело против Гуцул передано в суд", True), ("Возбуждено дело о незаконном финансировании", True),
                    ("Гуцул задержана в аэропорту", True), ("Instanța a amânat ședința în dosarul Tauber", True),
                    ("Dosarul penal al lui Plahotniuc, trimis în judecată", True), ("UE: active blocate pentru 5 persoane", True),
                    ("Instanțele au respins apelul", True), ("Дело «Чёрный кулёк»: записи с Додоном", True),
                    ("Думбраван - о деле Шора: «Мы на финишной прямой»", True),
                    ("Restricțiile de activitate impuse Partidului „Inima Moldovei” vor expira", True)]:
    check(f"despre sancțiuni? „{title[:45]}”", m.sanctions_related(title), want)

# 24. (16.12.2026) postări Telegram fără legătură cu sancțiunile, care treceau doar prin „procuror”, „CNA”, „dosar”…
P1 = ("Procurorul din Troyes a anunțat rezultatele percheziților din Cipru: pierderi de 48 de milioane de euro în Europa, "
      "circa 2.600 de victime și bunuri sechestrate de 5,6–6,8 milioane de euro. Schemă de investiții crypto.")
P2 = ("Proiectul privind atribuțiile SIS nu are avize pozitive de la Ministerul Justiției, Guvern și CNA. "
      "Dosarul a fost depus în Parlament.")
P3 = "Adunarea Populară din Comrat își începe activitatea pe 18 decembrie. Procesul de constituire a fost anunțat de bașcan."
check("Troyes/crypto, nimeni numit → doar în dosar", m.tg_sanctions_related(P1, None, []), False)
check("SIS (CNA, dosar), nimeni numit → doar în dosar", m.tg_sanctions_related(P2, None, []), False)
check("Adunarea Populară (doar_dosar nu e „numit”) → doar în dosar", m.tg_sanctions_related(P3, None, []), False)
check("„CNA” singur nu mai e sancțiune nici cu persoană numită", m.tg_sanctions_related("Plahotniuc a vorbit despre CNA", None, [17]), False)
check("dosarul unei persoane numite trece", m.tg_sanctions_related("Instanța de apel a fixat ședințe în dosarul Plahotniuc", None, [17]), True)
check("percheziții la o persoană numită trec", m.tg_sanctions_related("Procurorii au făcut percheziții la Guțul", None, [5]), True)
check("sancțiunile trec și fără persoană numită", m.tg_sanctions_related("UE a adoptat sancțiuni noi", None, []), True)
check("Уголовное дело: trece doar cu persoană numită", [m.tg_sanctions_related("Уголовное дело передано в суд", None, []),
      m.tg_sanctions_related("Уголовное дело против Гуцул передано в суд", None, [5])], [False, True])

# 25. (16.12.2026) știre de presă găsită prin căutare după nume, dar fără persoană numită în titlu: doar cu cuvinte de sancțiuni
K = ("Filip Kirkorov pierde definitiv procesul cu Poliția de Frontieră: Artistul rus rămâne cu interdicție de intrare "
     "în Moldova - TV8.md")
check("Kirkorov (interdicție de intrare, proces) NU atribuit prin căutare", m.tg_sanctions_related(K, None, []), False)
check("„Două moldovence… sancționate de SUA” rămâne atribuit prin căutare",
      m.tg_sanctions_related("Două moldovence au fost sancționate de SUA", None, []), True)

# 22. EUR-Lex: doar tabelul „Modificat prin”, nu meniurile; traducere în română; Canal5/Канал5 la ore diferite
pagina = ["Regulament - 2023/888 - EN - EUR-Lex", "Skip to main content", "Log in", "My EUR-Lex", "English",
          "Modified by:", "Relation", "Comment", "Subdivision concerned", "From",
          "Corrected by", "32023R0888R(01)", "(ES, MT)",
          "Modified by", "32026R1358", "adăugare", "anexă I secțiune A punct 28", "15/06/2026",
          "Affected by case:", "Inapplicability requested by 62023TN0489", "Hidden intermediate versions"]
check("EUR-Lex: doar actele care modifică", m.eurlex_relations(pagina),
      ["Rectificat prin 32023R0888R(01): (ES, MT)", "Modificat prin 32026R1358: adăugare, anexă I secțiune A punct 28, 15/06/2026"])
check("titlu rusesc → de tradus", m.needs_ro("Кому униря, а кому – оккупация"), True)
check("titlu englezesc → de tradus", m.needs_ro("Moldovan oligarch sanctioned by the UK"), True)
check("titlu românesc → rămâne", m.needs_ro("Pentru unii – unirea, pentru alții – ocupație"), False)
os.environ.pop("MONITOR_NO_TRANSLATE", None)
m._tr_google = lambda text: ("Pentru unii unirea, pentru alții ocupația. La Chișinău s-a discutat de ce Moldova nu este România", "ru")
st = {"recent_news": []}
ru = {"title": "Кому униря, а кому – оккупация. В Кишинёве обсуждали, почему Молдова не Румыния", "link": "https://t.me/kanal5/9",
      "outlet": "Telegram · Канал5", "tg": "kanal5"}
m.translate_item(st, ru)
check("postarea rusească e tradusă (originalul păstrat)", (ru["title"].startswith("Pentru unii"), ru["title_orig"].startswith("Кому")), (True, True))
rec = m.remember_news(st, ru, [9], m.dt.datetime(2026, 12, 3, 17, 37, tzinfo=m.dt.timezone.utc))
ro = {"title": "Pentru unii – unirea, pentru alții – ocupație. La Chișinău s-a vorbit de ce Moldova nu e România",
      "link": "https://t.me/canal5/9", "outlet": "Telegram · Canal5", "tg": "canal5"}
check("Канал5 19:37 (RU) și Canal5 20:47 (RO) = aceeași știre",
      m.find_duplicate(st, ro, m.dt.datetime(2026, 12, 3, 18, 47, tzinfo=m.dt.timezone.utc), hits=[9]) is rec, True)
check("o altă postare Canal5 despre Furtună în aceeași zi rămâne separată",
      m.find_duplicate(st, {"title": "Furtună a depus flori la monumentul lui Ștefan cel Mare", "link": "https://t.me/canal5/10",
                            "outlet": "Telegram · Canal5", "tg": "canal5"},
                       m.dt.datetime(2026, 12, 3, 19, 0, tzinfo=m.dt.timezone.utc), hits=[9]) is None, True)
os.environ["MONITOR_NO_TRANSLATE"] = "1"

# 23b. (04.12) traducerile tăiate (Haiku gândea și rămânea fără max_tokens) nu se mai păstrează
os.environ.pop("MONITOR_NO_TRANSLATE", None)
check("tăiat: un singur cuvânt din titlu", m.looks_cut("Stoianoglo", "Стояногло выиграл, но может проиграть? Кто возьмет Гагаузию, и при чем тут Шор"), True)
check("tăiat: paranteză deschisă", m.looks_cut("Maryland Eastern Shore Hawks (", "Мэриленд Истерн Шор Хокс (жен) - Колорадо Буфалос (жен): прогнозы 28 ноября 2026, ставки Баскетбол WNCAA"), True)
check("tăiat: ghilimele deschise", m.looks_cut("Spătaru, după transmiterea dosarului lui Șor în instanță: „Am", 'Спэтару после передачи в суд дела Шора: "Я была агентом под прикрытием"'), True)
check("traducere întreagă: nu e tăiată", m.looks_cut("Spătaru, după transmiterea dosarului lui Șor în instanță: „Am fost agent sub acoperire”", 'Спэтару после передачи в суд дела Шора: "Я была агентом под прикрытием"'), False)
check("titlu scurt tradus scurt: nu e tăiat", m.looks_cut("💸 Să fie investigați toți banii", "💸 Пусть расследуют все деньги"), False)
_orig = "Стояногло выиграл, но может проиграть? Кто возьмет Гагаузию, и при чем тут Шор"
_full = "Stoianoglo a câștigat, dar ar putea pierde? Cine ia Găgăuzia și ce legătură are Șor"
_st = {"tr_cache": {m.hashlib.sha1(_orig.encode()).hexdigest()[:16]: "Stoianoglo"}}
m._tr_google = lambda text: ("Stoianoglo", "ru")
m._TR_COUNT[0] = 0
check("traducerea tăiată nu e întoarsă și nici păstrată", (m.to_ro(_st, _orig), len(_st["tr_cache"])), ("", 0))
m._tr_google = lambda text: (_full, "ru")
check("se traduce din nou, întreg", m.to_ro(_st, _orig), _full)
_p = os.path.join(m.DATA, "mentiuni", "98-test.json")
m.save_json(_p, [{"data": "2026-11-16", "tip": "stire", "titlu": "Stoianoglo", "titlu_original": _orig, "link": "https://x.md/a", "publicatie": "x"}])
_st = {}
m.translate_mentions(_st, type("M", (), {"persons": []})())
_x = m.load_json(_p, [])[0]
check("dosar: titlul tăiat e refăcut din original", (_x["titlu"], _x.get("titlu_original")), (_full, _orig))
os.remove(_p)
os.remove(_p[:-5] + ".md") if os.path.exists(_p[:-5] + ".md") else None
os.environ["MONITOR_NO_TRANSLATE"] = "1"

# 23b2. (05.12) traducerea dosarelor: cele mai vechi titluri întâi, din toate dosarele (A0x/O0x nu mai rămân în rusă)
os.environ.pop("MONITOR_NO_TRANSLATE", None)
m._tr_google = lambda text: ("RO " + text, "ru") if m.is_cyrillic(text) else (text, "ro")
m._TR_COUNT[0] = 0
_pa = os.path.join(m.DATA, "mentiuni", "01-test.json")
_pb = os.path.join(m.DATA, "mentiuni", "A99-test.json")
m.save_json(_pa, [{"data": "2026-12-04", "tip": "stire", "titlu": f"Новость номер {i} о санкциях", "link": f"https://x.md/{i}",
                   "publicatie": "x"} for i in range(30)] +
            [{"data": "2026-11-01", "tip": "stire", "titlu": "Dragi prieteni!", "link": "https://x.md/dp", "publicatie": "x"}])
m.save_json(_pb, [{"data": "2026-12-03", "tip": "stire", "titlu": "Лянкэ заметили в аэропорту Пекина", "link": "https://x.md/b",
                   "publicatie": "x"}])
_st = {}
_n = m.translate_mentions(_st, type("M", (), {"persons": []})())
check("dosarul A99 (mai vechi) e tradus chiar dacă 01 are 30 de titluri noi", m.load_json(_pb, [])[0]["titlu"].startswith("RO "), True)
check("se numără doar traducerile reușite", _n, 24)
_dp = [x for x in m.load_json(_pa, []) if x["link"] == "https://x.md/dp"][0]
check("titlul deja în română: încercare numărată", _dp.get("tr_incercari"), 1)
for _ in range(4):
    m._TR_COUNT[0] = 0
    m.translate_mentions(_st, type("M", (), {"persons": []})())
_dp = [x for x in m.load_json(_pa, []) if x["link"] == "https://x.md/dp"][0]
check("după 3 încercări nu mai ocupă locul altor titluri", _dp.get("tr_incercari"), 3)
check("toate titlurile rusești ajung traduse", sum(1 for x in m.load_json(_pa, []) if not x["titlu"].startswith("RO ") and x["link"] != "https://x.md/dp"), 0)
# (08.12) un titlu rusesc cu 3 eșecuri trecătoare nu rămâne definitiv netradus
m.save_json(_pb, [{"data": "2026-12-07", "tip": "telegram", "titlu": "По делу Плахотнюка проходит заседание",
                   "link": "https://t.me/canal5ru/78125", "publicatie": "x", "tr_incercari": 3}])
m._TR_COUNT[0] = 0
m.translate_mentions(_st, type("M", (), {"persons": []})())
check("titlul rusesc cu 3 eșecuri trecătoare e reîncercat și tradus", m.load_json(_pb, [])[0]["titlu"].startswith("RO "), True)
m.save_json(_pb, [{"data": "2026-12-07", "tip": "telegram", "titlu": "По делу Плахотнюка проходит заседание",
                   "link": "https://t.me/canal5ru/78125", "publicatie": "x", "tr_incercari": m.TR_MAX_CYR}])
m._TR_COUNT[0] = 0
m.translate_mentions(_st, type("M", (), {"persons": []})())
check("după limita pentru chirilică nu mai e reîncercat", m.load_json(_pb, [])[0].get("tr_incercari"), m.TR_MAX_CYR)
for _p in (_pa, _pb):
    os.remove(_p)
    os.remove(_p[:-5] + ".md") if os.path.exists(_p[:-5] + ".md") else None
os.environ["MONITOR_NO_TRANSLATE"] = "1"

# 23c. (04.12, aprobat de utilizatoare) „Eastern Shore”/„Истерн Шор” nu e Șor
_pers = json.load(open(os.path.join(os.path.dirname(m.__file__), "persons.json"), encoding="utf-8"))
_mt = m.Matcher(_pers)
check("pronosticul sportiv cu „Истерн Шор” nu e despre Șor",
      _mt.in_text("Мэриленд Истерн Шор Хокс (жен) - Колорадо Буфалос (жен): прогнозы 28 ноября 2026, ставки Баскетбол WNCAA"), [])
check("știrea reală despre Șor rămâne", _mt.in_text("Имущество Шора на 31,5 млн леев выставят на аукцион в Кишиневе"), [1])
check("Șor numit lângă „Eastern Shore” rămâne", _mt.in_text("Eastern Shore și Ilan Șor, în Moldova"), [1])

# 23d. (09.12, aprobat de utilizatoare) comisarul militar ucrainean „Vitalii Plahotniuk” nu e Plahotniuc
check("comisarul din Rivne nu e Plahotniuc",
      _mt.in_text("Comisarii militari din Rivne Alexandr Litvinenko și Vitalii Plahotniuk i-au transformat pe mobilizați în șerbi"), [])
check("comisarul din Rivne (rusă) nu e Plahotniuc",
      _mt.in_text("Военкомы Ровно Александр Литвиненко и Виталий Плахотнюк превратили мобилизованных в крепостных"), [])
check("știrea reală despre Plahotniuc rămâne", _mt.in_text("Владимир Плахотнюк остается под арестом"), [17])

# 24. (03.12) EUR-Lex prin Cellar/SPARQL; presa de stat rusă marcată
def _fake_sparql(url):
    if "amends" in m.urllib.parse.unquote_plus(url):
        b = [{"celex": {"value": "32024R0739"}, "date": {"value": "2024-02-22"}},
             {"celex": {"value": "32026R1358"}, "date": {"value": "2026-06-15"}}]
    else:
        b = [{"celex": {"value": "32023R0888R(01)"}}]
    return json.dumps({"results": {"bindings": b}}).encode()
check("Cellar: actele care modifică/rectifică", m.cellar_relations("32023R0888", _fake_sparql),
      ["Modificat prin 32024R0739: 22/02/2024", "Modificat prin 32026R1358: 15/06/2026", "Rectificat prin 32023R0888R(01)"])
for outlet, url, want in [("Ритм Евразии", "https://www.ritmeurasia.ru/news/1", True),
                          ("Telegram · Sputnik Молдова", "https://t.me/sputnikmd/12", True),
                          ("", "https://ria.ru/2026/x.html", True), ("Вести.md", "https://vesti.md/x", False),
                          ("Ziarul de Gardă", "https://www.zdg.md/x", False), ("Telegram · Canal5", "https://t.me/canal5/1", False)]:
    check(f"presă de stat rusă? {outlet or url}", m.state_media(outlet, url), want)
ev = {"item": {"title": "Таубер: Молдавия отказывается от государственности", "link": "https://www.ritmeurasia.ru/news/1",
               "outlet": "Ритм Евразии", "pub": ""}, "persons": [6], "rec": {}}
check("marcajul apare în mesaj", "(presă de stat rusă)" in m.fmt_news(ev, mt), True)

# 25. (03.12, simularea rulării de mâine) postarea de pe canalul propriu nu se pierde ca „același eveniment” cu presa
st = {"recent_news": []}
t0 = m.dt.datetime(2026, 12, 3, 12, 0, tzinfo=m.dt.timezone.utc)
m.remember_news(st, {"title": "Igor Dodon i-a cerut președintei Maia Sandu să o grațieze pe fosta guvernatoare a autonomiei găgăuze, Evghenia Guțul",
                     "link": "https://jurnal.md/x", "outlet": "JurnalTV"}, [5], t0)
own = {"title": "Regimul Sandu și guvernul Munteanu continuă represiunile politice împotriva Găgăuziei",
       "link": "https://t.me/evgheniagutul/902", "outlet": "Telegram · evgheniagutul", "tg": "evgheniagutul", "tg_owner": 5}
check("postarea Guțul de pe canalul propriu nu e „dublură” a știrii despre grațiere",
      m.find_duplicate(st, own, t0 + m.dt.timedelta(hours=20), hits=[5]) is None, True)
press = dict(own, tg_owner=None, tg=None, link="https://ex.md/y", outlet="Ex")
check("aceeași frază în presă rămâne comparată pe eveniment", m.find_duplicate(st, press, t0 + m.dt.timedelta(hours=20), hits=[5]) is not None, True)

# 26. verificarea linkurilor: rețelele sociale nu sunt declarate „moarte” automat
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import verifica_linkuri as vl  # noqa: E402
check("facebook = rețea socială", vl.social("https://www.facebook.com/vlahmd"), True)
check("petrov.md nu e rețea socială", vl.social("https://petrov.md"), False)
# 26b. adresă cu litere chirilice în cale: se codează, nu mai dă UnicodeEncodeError
check("URL chirilic codat", vl.ascii_url("https://stopfals.md/ro/article/prodviгаet-181582"),
      "https://stopfals.md/ro/article/prodvi%D0%B3%D0%B0et-181582")
check("URL deja codat rămâne neschimbat", vl.ascii_url("https://ex.md/a%20b?x=1&y=2"), "https://ex.md/a%20b?x=1&y=2")

# 27. memento de revizuire pentru persoanele conexe (protecția datelor)
import tempfile  # noqa: E402
_f = os.path.join(tempfile.mkdtemp(), "conexe.json")
json.dump([{"id": "A09-x", "nume": "X Y", "revizuire": "2027-06-03"}], open(_f, "w", encoding="utf-8"))
_st = {}
_d = lambda s: m.dt.datetime.fromisoformat(s + "T09:00:00+00:00")  # noqa: E731
check("înainte de termen: fără memento", len(m.review_alerts(_st, _d("2027-06-02"), _f)), 0)
check("la termen: memento", len(m.review_alerts(_st, _d("2027-06-03"), _f)), 1)
check("a doua zi: nu se repetă", len(m.review_alerts(_st, _d("2027-06-04"), _f)), 0)
check("după o săptămână: din nou", len(m.review_alerts(_st, _d("2027-06-10"), _f)), 1)
check("conexe.json real are revizuire la A01/A02",
      all(c.get("revizuire") and c.get("motiv_monitorizare") for c in json.load(open(os.path.join(os.path.dirname(m.__file__), "site", "continut", "conexe.json"), encoding="utf-8"))), True)

# 28. 04.12.2026: în canal doar știrile zilei; data reală din pagina articolului bate data din Google News
_now = m.dt.datetime(2026, 12, 4, 5, 15, tzinfo=m.dt.timezone.utc)
m.TZ = m.ZoneInfo("Europe/Chisinau")
check("data din meta article:published_time",
      m.article_date('<meta property="article:published_time" content="2024-04-11T10:20:00+03:00" />').date().isoformat(), "2024-04-11")
check("data din meta cu content înaintea numelui",
      m.article_date('<meta content="2023-06-02 08:00:00" itemprop="datePublished">').date().isoformat(), "2023-06-02")
check("data din JSON-LD", m.article_date('{"@type":"NewsArticle","dateModified":"2026-12-03T10:00:00Z","datePublished":"2019-02-01T09:00:00Z"}').year, 2019)
check("data din adresă", m.article_date("", "https://ex.md/2022/05/17/stire/").date().isoformat(), "2022-05-17")
check("data afișată sub titlu (ava.md, fără etichete)",
      m.article_date('<div class="side">04.12.2026</div><h1>Плахотнюк: Мы постоянно проводим оценку</h1><span class="date">27.03.2018 09:40</span>').date().isoformat(), "2018-03-27")
check("fără dată", m.article_date("<html></html>", "https://ex.md/stire"), None)
_vechi = {"pub": "2026-12-03T22:00:00+00:00", "real_pub": "2024-04-11T07:20:00+00:00"}
check("știre veche readusă de Google: oprită", m.stale_reason(_vechi, 24, _now).startswith("publicată 11.04.2024"), True)
check("știre de azi: trece", m.stale_reason({"pub": "2026-12-03T22:00:00+00:00", "real_pub": "2026-12-04T04:00:00+00:00"}, 24, _now), "")
check("fără dată reală: contează data din flux", m.stale_reason({"pub": "2026-12-02T08:00:00+00:00"}, 24, _now) != "", True)
_ev = [{"type": "news", "quiet": False, "item": dict(_vechi, title="Marina Tauber, în lista SUA")},
       {"type": "news", "quiet": False, "item": {"title": "Azi", "pub": m.dt.datetime.now(m.dt.timezone.utc).isoformat()}}]
check("mark_stale: una oprită", m.mark_stale(_ev, 24), 1)
check("știrea veche: doar în dosar, cu data reală", (_ev[0]["quiet"], _ev[0]["item"]["pub"][:10], _ev[1]["quiet"]),
      ("vechi", "2024-04-11", False))
check("raționamentul Haiku nu e traducere",
      m.looks_cut("Opinia / Fostul șef al Găgăuziei... \n\nWait, let me translate carefully: x", "Мнение/ Башкан пост-Гуцул"), True)
check("traducere normală acceptată", m.looks_cut("Opinie / Bașcanul post-Guțul", "Мнение/ Башкан пост-Гуцул"), False)

check("dată relativă sub titlu (moldpres: „Acum 10 ore”)",
      round((m.dt.datetime.now(m.dt.timezone.utc) - m.article_date('<h1>Chișinăul este deschis</h1><span>Politică / Acum 10 ore</span>')).total_seconds() / 3600), 10)
check("dată relativă în rusă", round((m.dt.datetime.now(m.dt.timezone.utc) - m.article_date('<h1>Т</h1><span>3 часа назад</span>')).total_seconds() / 3600), 3)
_g = {"pub": m.dt.datetime.now(m.dt.timezone.utc).isoformat(), "link": "https://news.google.com/rss/articles/X", "page_ok": False}
check("Google News fără dată reală (pagina blocată): nu intră în canal", m.stale_reason(_g, 24).startswith("dată neverificată"), True)
check("flux direct fără dată reală: data fluxului e de încredere",
      m.stale_reason({"pub": m.dt.datetime.now(m.dt.timezone.utc).isoformat(), "link": "https://www.zdg.md/x"}, 24), "")
m._SITE_FEEDS["realitatea.md"] = [(m._bare("https://realitatea.md/stire-noua/"), m.dt.datetime(2026, 12, 4, 6, tzinfo=m.dt.timezone.utc))]
check("data din fluxul publicației (pagina blocată)", m.feed_date("https://realitatea.md/stire-noua/?utm_source").day, 4)
check("articol vechi: lipsește din fluxul publicației", m.feed_date("https://realitatea.md/membrii-partidului-sor/?utm_source"), None)


# 30. (04.12) calificarea surselor A1–A5 (site/continut/niveluri_surse.json)
for _o, _u, _w in [("", "https://procuratura.gov.md/x", "A1"), ("", "https://eur-lex.europa.eu/x", "A1"),
                   ("", "https://sanctionssearch.ofac.treas.gov/x", "A1"), ("Ziarul de Gardă", "https://www.zdg.md/x", "A2"),
                   ("IPN", "https://news.google.com/rss/articles/X", "A2"), ("", "https://exemplu-nou.ro/x", "A3"),
                   ("Sputnik Moldova", "https://sputnik.md/x", "A4"), ("", "https://md.kp.media/x", "A4"),
                   ("Telegram · TV8", "https://t.me/s/tv8md/1", "A2"), ("Telegram · x", "https://t.me/canal_anonim_nou/5", "A5")]:
    check(f"nivel {_w}: {_o or _u}", m.source_level(_o, _u), _w)
check("nivelul NU apare în mesaj (07.12)", "<code>A" in m.fmt_news(ev, mt), False)

# 30. 04.12.2026: organizațiile monitorizate (O01 Partidul Șor, O02 Adunarea Populară a Găgăuziei)
_auto = json.load(open(os.path.join(os.path.dirname(m.__file__), "data", "persoane_auto.json"), encoding="utf-8"))
_org = [p for p in _auto["persoane"] if str(p.get("n", "")).startswith("O")]
mo = m.Matcher(persons + _org)
for _t, _w in [("Partidului Șor i-au fost confiscate bunurile", [1, "O01"]), ("Fostul partid «Șor» a finanțat protestele", [1, "O01"]),
               ("Бывшие члены партии «Шор» создали блок", [1, "O01"]), ("Shor Party sanctioned by Canada", ["O01"]),
               ("Ilan Șor a vorbit la Moscova", [1]), ("Eastern Shore news", []),
               ("Adunarea Populară a Găgăuziei a adoptat bugetul", ["O02"]), ("Deputații Adunării Populare au votat la Comrat", ["O02"]),
               ("Народное собрание Гагаузии собралось на сессию", ["O02"]), ("Народное собрание Болгарии приняло закон", []),
               ("Adunarea Populară Națională a Chinei", [])]:
    check(f"organizații: „{_t}”", mo.in_text(_t), _w)
check("Adunarea Populară: știrile obișnuite doar în dosar", mo.doar_dosar, {"O02"})
# O03 Rețeaua A7: „A7” singur nu contează (mașini, telefoane, autostrăzi), doar denumirile compuse și A7A5 cu un cuvânt-cheie
for _t, _w in [("Rețeaua A7 a fost desemnată organizație criminală transnațională", ["O03"]), ("Компания А7 опровергла связи с Ираном", ["O03"]),
               ("Stablecoinul A7A5 atinge un rulaj record", ["O03"]), ("UK sanctions A7 Agent and Old Vector", ["O03"]),
               ("Audi A7 Sportback review", []), ("Samsung Galaxy A7 price", []), ("Autostrada A7 închisă pentru reparații", [])]:
    check(f"A7: „{_t}”", mo.in_text(_t), _w)
check("A7: numele din listele de sancțiuni", mo.in_name("A7 LIMITED LIABILITY COMPANY"), ["O03"])
# O04 Evrazia: grafia „Evrazia” e specifică; „Евразия” singur (regiunea, Uniunea Eurasiatică) nu contează
for _t, _w in [("Organizația Evrazia a organizat o excursie la Moscova", ["O04"]), ("АНО «Евразия» объявила новый конкурс", ["O04"]),
               ("Евразия: экономический союз растет", []), ("Форум Евразия в Казани", [])]:
    check(f"Evrazia: „{_t}”", mo.in_text(_t), _w)

# O05–O17: denumiri complete; cuvintele generice („Победа”, „Șansă”, „Moldova Mare”, „inima Moldovei”, „PACE”, „Stark Industries” fără context) nu contează
for _t, _w in [("Blocul Victorie al lui Șor nu a fost înregistrat de CEC", ["O05"]), ("Блок «Победа» провел съезд в Москве", ["O05"]),
               ("Victorie la Wimbledon pentru Simona Halep", []), ("Победа сборной России по хоккею", []),
               ("Partidul Șansă a fost dizolvat de Curtea de Apel", ["O06"]), ("A avut o șansă mare la Moldova", []),
               ("Partidul Renaștere al Nataliei Parasca", ["O07"]), ("Болгарская партия «Возрождение» выиграла места в парламенте", []),
               ("Partidul Moldova Mare își reia activitatea", ["O08"]), ("Ideea de Moldova Mare în istoriografie", []),
               ("Partidul Republican Inima Moldovei condus de Irina Vlah", ["O09"]), ("Orheiul vechi, inima Moldovei, atrage turiști", []),
               ("Curtea de Apel a dizolvat partidul FASM", ["O10"]), ("FASM assembler release notes", []),
               ("Partidul PACE contestă decizia CEC", ["O11"]), ("Sesiunea PACE de la Strasbourg", []),
               ("Народный союз Гагаузии объединился с партией", ["O12"]),
               ("Fundația Miron Șor a distribuit ajutoare la Orhei", ["O13"]), ("Фонд IFAVIS провел турнир", ["O14"]),
               ("Mișcarea pentru Uniunea Vamală a organizat un miting", ["O15"]), ("Media Resurse a rămas fără licență", ["O16"]),
               ("UE sancționează Stark Industries pentru găzduire", ["O17"]), ("Stark Industries in the new Marvel movie", [])]:
    check(f"Organizații: „{_t}”", [x for x in mo.in_text(_t) if str(x).startswith("O")], _w)
check("grafia RO a lui Leancă după traducerea lui „Лянке”",
      m.fix_names("Moldova a cerut Interpolului un mandat de arestare pentru Iurie Lianke"),
      "Moldova a cerut Interpolului un mandat de arestare pentru Iurie Leancă")

m.NAME_FIX.clear()
m.set_name_fix(persons + _org)
check("organizațiile nu produc corecturi de nume (Adunării ≠ Adunarea)", [k for k in m.NAME_FIX if k.startswith(("Adun", "Partid"))], [])
_q = dict(m.feed_urls({"per_person": True, "url": "x?q={q}"}, _org))
check("Google News caută și forma „Partidului Șor”", "Partidului" in m.urllib.parse.unquote(_q["O01"]), True)
_a = {"persoane": [{"n": "A01", "name": "a"}, {"n": "A02", "name": "b"}, {"n": "O01", "name": "c"}, {"n": "O02", "name": "d"}],
      "propuse": [{"name": "Ion Popescu", "variants": ["Ion Popescu"]}], "aprobate": ["Ion Popescu"], "excluse": []}
check("aprobarea unei persoane după organizații dă A03", m.apply_approvals(_a)[0]["n"], "A03")
_f2 = os.path.join(tempfile.mkdtemp(), "organizatii.json")
json.dump([{"id": "O09-x", "nume": "Org X", "organizatie": True, "revizuire": "2027-06-04"}], open(_f2, "w", encoding="utf-8"))
_r = m.review_alerts({}, _d("2027-06-04"), _f2)
check("memento de revizuire pentru organizații", len(_r) == 1 and "organizație" in _r[0] and "organizatii.json" in _r[0], True)

# 04.12.2026: listele oficiale nu publică prima citire a entităților noi și nici desemnările vechi;
# blocurile sunt narative și grupate; stil „Onest Light”; sursa căzută → alternativă sau nepublicat
check("Onest Light: litere bold unicode → text obișnuit, fără emoji",
      m.onest_clean("⚖️ ⚖️ 𝗔𝘀𝘁𝗮𝘇𝗶, 𝟒 𝗱𝗲𝗰𝗲𝗺𝗯𝗿𝗶𝗲 🔥🔥 #urgent"), "Astazi, 4 decembrie")
check("Onest Light: MAJUSCULELE devin text normal", m.onest_clean("ULTIMA ORĂ!!! ȘOR A FOST CONDAMNAT"),
      "Ultima oră! șor a fost condamnat")
_src = {"key": "ofac", "label": "SUA · OFAC SDN", "parser": "x", "url": ""}
_today = m.dt.date.today()
_recs = [{"id": "R1", "names": ["SHOR, Ilan"], "programme": "RUSSIA", "date": _today.isoformat(), "details": {}, "url": "https://o/1"},
         {"id": "R2", "names": ["SHOR, Ilan Miron"], "programme": "RUSSIA", "date": "2022-10-26", "details": {}, "url": "https://o/2"}]
m.PARSERS["x"] = lambda data, cfg: [dict(r) for r in _recs]
_fetch = m.fetch
m.fetch = lambda url, timeout=60, retries=3: b""
_p_old = [p for p in persons if p["n"] != 1]
_st = {}
m.run_sanctions_list(_src, m.Matcher(_p_old), _st)  # instantaneu fără Ilan Șor
_ev, _note = m.run_sanctions_list(_src, mt, _st)  # Ilan Șor abia adăugat în monitorizare
check("prima citire a unei entități nou urmărite nu se publică", (_ev, "prima citire" in _note), ([], True))
_recs.append({"id": "R3", "names": ["SHOR, Ilan M."], "programme": "RUSSIA", "date": _today.isoformat(), "details": {}, "url": "https://o/3"})
_recs.append({"id": "R4", "names": ["SHOR, I."], "programme": "RUSSIA", "date": "2023-05-30", "details": {}, "url": "https://o/4"})
_recs[3]["names"] = ["SHOR, Ilan Mironovich"]
_ev, _note = m.run_sanctions_list(_src, mt, _st)
check("desemnare veche apărută acum: nepublicată, cea de azi: publicată", (len(_ev), "R3" in str(_ev), "2023" in str(_ev)),
      (1, False, False))
check("bloc narativ cu steag, țară și link pe numele listei",
      ("🇺🇸 <b>SUA a inclus Ilan Șor în lista SDN a OFAC</b>" in _ev[0]["text"], '<a href="https://o/3">lista SDN a OFAC</a>' in _ev[0]["text"],
       "Data desemnării" in _ev[0]["text"], "alias" in _ev[0]["text"]),
      (True, False, False, False))
check("lista: fără „Sursa:”, hyperlink pe cuvintele faptului (11.12)",
      ("Sursa:" in _ev[0]["text"], '<a href="https://o/3">o desemnare nouă</a>' in _ev[0]["text"]), (False, True))
_recs += [{"id": f"G{i}", "names": [f"SHOR, Ilan Grup{i}"], "programme": "CYBER4", "date": _today.isoformat(), "details": {},
           "url": "https://o/g"} for i in range(3)]
_ev, _ = m.run_sanctions_list(_src, mt, _st)
check("mai multe înregistrări ale aceleiași entități = un singur bloc", (len(_ev), "3 desemnări noi" in _ev[0]["text"]), (1, True))
_p_less = [p for p in persons if p["n"] != 1]
_ev, _ = m.run_sanctions_list(_src, m.Matcher(_p_less), _st)
check("o entitate scoasă din monitorizare nu apare ca „scoasă din listă”", _ev, [])
# 07.12.2026: UE a reordonat aliasurile la 13 înregistrări (nimic schimbat) → nu e „modificare”
_recs[:] = [{"id": "E1", "names": ["Marina TAUBER", "Marina Tauberová"], "programme": "MDA", "date": "2023-05-30",
             "details": {"acte": ["a", "b"]}, "url": "https://eu/1"}]
_st = {}
m.run_sanctions_list(_src, mt, _st)
_st["list:ofac"]["E1"]["hash"] = "vechi"  # amprenta veche (calculată cu ordinea numelor)
_recs[0] = dict(_recs[0], names=["Marina Tauberová", "Marina TAUBER"], details={"acte": ["b", "a"]})
_ev, _ = m.run_sanctions_list(_src, mt, _st)
check("aliasuri doar reordonate: nicio noutate", _ev, [])
_recs[0] = dict(_recs[0], names=["Marina Tauberová", "Marina TAUBER", "Marina TAUBEROVA"])
_ev, _ = m.run_sanctions_list(_src, mt, _st)
check("nume nou real: noutate scurtă, fără alias/regim/dată", (len(_ev), "variantă nouă a numelui" in _ev[0]["text"],
      "Regimul" in _ev[0]["text"], "S-a schimbat numele" in _ev[0]["text"], "<a href" in _ev[0]["text"]),
      (1, True, False, False, True))
# 08.12.2026: filtrul „legat de Moldova” (OFAC pe Iran: Alina Samson, Zolos Shipping) — la pornire doar instantaneu,
# apoi orice desemnare nouă cu cetățenie/act/sediu moldovenesc se publică, chiar dacă persoana nu e în registru
_srcm = dict(_src, text_filter=["nationality Moldova", r"\(Moldova\)"])
_recs[:] = [{"id": "M1", "names": ["POPESCU, Ion"], "programme": "IRAN-EO13902", "date": "", "url": "https://o/m1",
             "details": {"observații": "DOB 1970; nationality Moldova; Gender Male"}},
            {"id": "X1", "names": ["SMITH, John"], "programme": "SDGT", "date": "", "url": "https://o/x1",
             "details": {"observații": "nationality Greece"}}]
_st = {}
m.run_sanctions_list(_src, mt, _st)  # instantaneu fără filtru
_ev, _note = m.run_sanctions_list(_srcm, mt, _st)  # filtrul abia pornit: desemnarea existentă nu se publică
check("filtru Moldova la pornire: doar instantaneu", (_ev, "M1" in _st["list:ofac"], "X1" in _st["list:ofac"]), ([], True, False))
_recs.append({"id": "M2", "names": ["ZOLOS SHIPPING SRL"], "programme": "IRAN-EO13902", "date": "", "url": "https://o/m2",
              "details": {"observații": "Registration Number 1023600020550 (Moldova)"}})
_ev, _ = m.run_sanctions_list(_srcm, mt, _st)
check("filtru Moldova: firmă moldovenească nouă publicată", (len(_ev), "ZOLOS SHIPPING SRL" in _ev[0]["text"],
      "legată de Republica Moldova" in _ev[0]["text"]), (1, True, True))
# 11.12.2026: eroarea Kalinin — fișa 41 (n. 16.02.1977) completată cu variante noi a potrivit doi omonimi de pe lista SUA
# („inclus” Alexander Vladimirovich n. 1974, „scos” Aleksandr Olegovich n. 1983, deși ambii erau de mult în listă)
_srck = dict(_src, key="ofac")
_kal = [{"id": "OFAC-50294", "names": ["KALININ, Aleksandr Olegovich"], "programme": "RUSSIA-EO14024", "date": "", "url": "https://o/k1",
         "details": {"tip": "individual", "observații": "DOB 13 Jun 1983; nationality Russia"}},
        {"id": "OFAC-50949", "names": ["KALININ, Alexander Vladimirovich"], "programme": "RUSSIA-EO14024", "date": "", "url": "https://o/k2",
         "details": {"tip": "individual", "observații": "DOB 22 Feb 1974; nationality Russia"}},
        {"id": "OFAC-39597", "names": ["SHOR, Ilan Mironovich"], "programme": "RUSSIA-EO14024", "date": "", "url": "https://o/s",
         "details": {"tip": "individual", "observații": "DOB 06 Mar 1987; nationality Israel"}}]
_recs[:] = [dict(r) for r in _kal]
_p42 = [dict(p) for p in persons if p["n"] in (1, 41)]
_k_old = dict(next(p for p in _p42 if p["n"] == 41), variants=["Aleksandr Kalinin"], excluse_text=[])
_st = {}
_ev, _note = m.run_sanctions_list(_srck, m.Matcher([_p42[0], _k_old]), _st)  # instantaneu (codul vechi l-ar fi potrivit pe 50294)
check("omonim cu altă dată a nașterii: nu e atribuit fișei", ("OFAC-50294" in _st["list:ofac"], _ev), (False, []))
_ev, _note = m.run_sanctions_list(_srck, m.Matcher(_p42), _st)  # fișa 41 completată (variante noi, expresie exclusă)
check("Kalinin: fără „inclus”/„scos” în canal după completarea fișei (omonimul doar semnalat în ciorne)",
      ([e for e in _ev if not e.get("quiet")], [e.get("quiet") for e in _ev], "omonimi ignorați" in _note), ([], ["identitate"], True))
_recs.append({"id": "OFAC-61000", "names": ["KALININ, Aleksandr Petrovich"], "programme": "RUSSIA-EO14024", "date": "",
              "url": "https://o/k3", "details": {"tip": "individual", "observații": "DOB 01 Jan 1990"}})
_ev, _ = m.run_sanctions_list(_srck, m.Matcher(_p42), _st)
check("omonim nou: doar semnal în ciorne, nepublicat", (len(_ev), _ev[0].get("quiet") if _ev else None,
      "Omonim ignorat" in (_ev[0]["text"] if _ev else "")), (1, "identitate", True))
_recs.append({"id": "OFAC-61001", "names": ["KALININ, Aleksandr"], "programme": "RUSSIA-EO14024", "date": "",
              "url": "https://o/k4", "details": {"tip": "individual", "observații": "nationality Russia"}})
_ev, _ = m.run_sanctions_list(_srck, m.Matcher(_p42), _st)
check("desemnare nouă fără dată a nașterii: doar în ciorne, de verificat", (len(_ev), _ev[0].get("quiet") if _ev else None,
      "De verificat" in (_ev[0]["text"] if _ev else "")), (1, "identitate", True))
_recs.append({"id": "OFAC-61002", "names": ["KALININ, Aleksandr Valeryevich"], "programme": "RUSSIA-EO14024", "date": "",
              "url": "https://o/k5", "details": {"tip": "individual", "observații": "DOB 16 Feb 1977; POB Balti, Moldova"}})
_ev, _ = m.run_sanctions_list(_srck, m.Matcher(_p42), _st)
check("aceeași dată a nașterii: desemnare nouă publicată", (len(_ev), _ev[0].get("quiet") if _ev else None,
      "SUA a inclus Alexandr Kalinin" in (_ev[0]["text"] if _ev else "")), (1, False, True))
_recs.append({"id": "OFAC-20000", "names": ["SHOR, Ilan"], "programme": "SDGT", "date": "", "url": "https://o/s2",
              "details": {"tip": "individual", "observații": "DOB 06 Mar 1987"}})
_ev, _ = m.run_sanctions_list(_srck, m.Matcher(_p42), _st)
check("OFAC: înregistrare cu număr vechi abia acum potrivită: nu e desemnare nouă", _ev, [])
_recs[:] = [r for r in _recs if r["id"] != "OFAC-61002"]
_ev, _ = m.run_sanctions_list(_srck, m.Matcher(_p42), _st)
check("radiere reală (dispare din listă): publicată", (len(_ev), "a scos Alexandr Kalinin" in (_ev[0]["text"] if _ev else "")),
      (1, True))
check("data nașterii OFAC citită corect", m.record_dobs({"details": {"observații": "DOB 13 Jun 1983; alt. DOB 1984; Passport 1999"}}),
      {(1983, 6, 13), (1984, None, None)})
m.fetch = _fetch

_alive = m._alive
m._alive = lambda u: u if "bun" in u else ""
_e1 = {"type": "news", "persons": [1], "item": {"title": "t", "link": "https://mort.md/1", "primary": []},
       "rec": {"also_links": [{"outlet": "Alt Site", "link": "https://bun.md/2"}]}}
_e2 = {"type": "news", "persons": [1], "item": {"title": "t", "link": "https://mort.md/3", "primary": []}, "rec": {}}
_e3 = {"type": "news", "persons": [1], "item": {"title": "t", "link": "https://t.me/x/1", "tg": "x"}, "rec": {}}
_old_env = os.environ.pop("MONITOR_NO_LINKCHECK", None)
_n = m.ensure_sources([_e1, _e2, _e3])
if _old_env:
    os.environ["MONITOR_NO_LINKCHECK"] = _old_env
m._alive = _alive
check("sursa căzută: se folosește altă publicație care a scris același lucru",
      (_e1["item"].get("article"), _e1["item"].get("outlet"), _e1.get("quiet")), ("https://bun.md/2", "Alt Site", None))
check("sursa căzută fără alternativă: nu se publică", (_e2.get("quiet"), _n), ("sursa", 1))
check("postarea Telegram nu e verificată din nou", _e3.get("quiet"), None)

_e = {"type": "news", "persons": [5], "rec": {}, "item": {"title": "𝗦𝗢𝗥𝗔 𝗘𝗩𝗚𝗛𝗘𝗡𝗜𝗘𝗜 🔥 a mulțumit", "link": "https://t.me/a/1",
      "outlet": "Telegram · A", "tg": "a", "summary": "𝗦𝗢𝗥𝗔 𝗘𝗩𝗚𝗛𝗘𝗡𝗜𝗘𝗜 🔥 a mulțumit. Ea a scris că familia cere grațierea. Alte detalii."}}
os.environ["MONITOR_NO_TRANSLATE"] = "1"
_rav = m.onest_apply([_e], mt, {}, {})
_line = m.fmt_tg_line(_e, mt)
check("Telegram: titlu fără unicode bold/emoji și descriere narativă",
      ("𝗦" in _line, "🔥" in _line, "familia cere grațierea" in _line, "Sursa: <a" in _line), (False, False, True, True))
check("RAV: bloc cu Riscuri/Amenințări/Vulnerabilități bold",
      m.rav_block({"riscuri": "r", "amenintari": "a", "vulnerabilitati": "v"}).count("<b>"), 4)
_msg = m.digest_message([_e], "H", "", mt, tail=m.rav_block({"riscuri": "r", "amenintari": "a", "vulnerabilitati": "v"}))
check("evaluarea RAV la finalul mesajului", _msg.rstrip().endswith("<b>Vulnerabilități:</b> v"), True)

# 05.12.2026: aprobări prin butoane în canalul de ciorne (persoană: Aprobă/Respinge; sursă: A1–A5 sau Respinge)
class FakeAdmin:
    chat_id, dry = "-100", False

    def __init__(self):
        self.asked, self.edited = [], {}

    def ask(self, text, rows):
        self.asked.append((text, rows))
        return len(self.asked)

    def edit(self, mid, text):
        self.edited[mid] = text
        return True


_T = os.environ["MONITOR_DATA"]
_cfgp, _nivp = os.path.join(_T, "cfg_btn.json"), os.path.join(_T, "niv_btn.json")
_cfg = {"sources": [{"key": "telegram", "type": "telegram", "channels": [{"ch": "vechi"}]}]}
json.dump(_cfg, open(_cfgp, "w"))
json.dump({"telegram": {"A3": ["noulcanal"], "A5": []}}, open(_nivp, "w"))
_adm, _st = FakeAdmin(), {"tg_pool": {"noulcanal": {"ch": "NoulCanal"}, "rau": {"ch": "rau"}}}
_ev = lambda ch: {"type": "news", "item": {"tg": ch, "title": "Postare despre sancțiuni", "link": "https://t.me/" + ch + "/1",
                                         "outlet": "Telegram · Canal " + ch}}
m.ask_channels(_adm, _st, [_ev("NoulCanal"), _ev("NoulCanal"), _ev("rau")])
check("câte un mesaj cu butoane pe canal nou", [len(r[1]) for r in _adm.asked], [2, 2])
check("butoanele unui canal: A1–A5 și Respinge", [t for t, _ in _adm.asked[0][1][0]] + [_adm.asked[0][1][1][0][0]],
      ["✅ A1", "✅ A2", "✅ A3", "✅ A4", "✅ A5", "❌ Respinge"])
m.ask_channels(_adm, _st, [_ev("NoulCanal")])
check("canalul deja propus nu e propus din nou", len(_adm.asked), 2)
_auto = m.load_auto()
m.ask_pending_persons(_adm, _st, _auto)  # propunerile rămase din testele de mai sus
_k = len(_adm.asked)
_auto["propuse"].append({"name": "Ana Test", "motiv": ["x"], "linked_to": ["Ilan Șor"]})
m.ask_pending_persons(_adm, _st, _auto)
m.ask_pending_persons(_adm, _st, _auto)
check("persoana propusă primește un singur mesaj", len(_adm.asked), _k + 1)
_tok = {e.get("ch") or e.get("nume"): k for k, e in _st["aprobari"].items()}
_log = m.apply_presses(_adm, _st, _auto, _cfg, _cfgp, _nivp,
                       {_tok["NoulCanal"]: ("A2", "D"), _tok["rau"]: ("r", "D"), _tok["Ana Test"]: ("a", "D")})
_c = json.load(open(_cfgp))["sources"][0]
check("canal aprobat: sursă fixă în config", [x["ch"] for x in _c["channels"]], ["vechi", "NoulCanal"])
check("canal respins: în „respinse”", _c["respinse"], ["rau"])
check("nivelul ales mutat în niveluri_surse", json.load(open(_nivp))["telegram"], {"A3": [], "A5": [], "A2": ["NoulCanal"]})
check("canalele decise ies din rezervă", _st["tg_pool"], {})
check("persoana aprobată ajunge la „aprobate”", m.load_auto()["aprobate"][-1], "Ana Test")
check("mesajele sunt schimbate, cu decizia", sorted(_adm.edited), [1, 2, _k + 1])
check("decizia apare în mesaj", "Aprobată ca A2" in _adm.edited[1] and "Alegerea se aplică" not in _adm.edited[1], True)
_n = len(_adm.edited)
m.apply_presses(_adm, _st, _auto, _cfg, _cfgp, _nivp, {_tok["rau"]: ("A1", "D")})
check("o propunere decisă nu se mai schimbă", (len(_adm.edited), json.load(open(_cfgp))["sources"][0]["respinse"]), (_n, ["rau"]))


# 05.12.2026: postări-rezumat Telegram (multe știri, câte una pe rând) și bugetul Claude
_dg = """🔵 ГЛАВНОЕ НА УТРО 5 ДЕКАБРЯ

🔹Сестра Евгении Гуцул обратилась к руководству Молдовы и лично к Майе Санду: Никакие политические разногласия не должны становиться причиной человеческих страданий
🔹Настоятель храма из Бешгиоза награжден орденом «Mihail Çakir»
🔹На железной дороге Джурджулешты - Кагул произошёл сход вагонов
🔹Экономика Молдовы будет расти, но каждый пятый житель останется за чертой бедности
🔹Смерть Любы Бабуцки осталась безнаказанной: Бородкина продолжает работать под другим именем

✔️Подпишись на ГРТ"""
check("rezumat recunoscut (5 rânduri-știre)", len(m.digest_lines(_dg)), 5)
_it = {"title": "🔵 ГЛАВНОЕ НА УТРО 5 ДЕКАБРЯ", "summary": _dg}
m.digest_focus(_it, mt)
check("rezumat: rămâne doar rândul cu Guțul", _it["summary"].startswith("Сестра Евгении Гуцул") and "Бабуцки" not in _it["summary"], True)
check("rezumat: titlul e rândul cu Guțul", _it["title"].startswith("Сестра Евгении Гуцул"), True)
_it2 = {"title": "x", "summary": _dg.replace("Евгении Гуцул", "актрисы")}
m.digest_focus(_it2, mt)
check("rezumat fără persoană urmărită: nimic de publicat", (_it2.get("digest_irelevant"), mt.in_text(_it2["title"] + _it2["summary"])), (True, []))
_normal = "Илан Шор заявил о новых санкциях.\n\nПо его словам, решение суда незаконно.\n🔹Подробнее на сайте партии и в нашем канале сегодня"
check("postare obișnuită: nu e rezumat", m.digest_lines(_normal), [])
_st = {"claude_cost": {m.dt.datetime.now(m.dt.timezone.utc).strftime("%Y-%m"): 9.0}}
check("peste bugetul lunar: Haiku, fără verificare", m.onest_models(_st, {"claude_buget_lunar_usd": 2.5}), ("claude-haiku-5-5", False))
check("sub buget: Sonnet cu verificare", m.onest_models({}, {}), ("claude-sonnet-5-5", True))
m.CLAUDE_USE.append(("claude-sonnet-5-5", 3000, 1500))
_st2 = {}
check("cost estimat înregistrat", round(m.claude_record(_st2), 3), 0.021)
# deciziile venite imediat prin programul Cloudflare (workflow „aprobare” → state/decizii/<propunere>.json)
_dd = os.path.join(_T, "decizii")
os.makedirs(_dd, exist_ok=True)
_st2 = {"aprobari": {"s9": {"tip": "sursa", "ch": "x", "stare": "asteapta"}}}
json.dump({"token": "s9", "stare": "A4", "decis": "2026-12-05T13:00", "de": "D"}, open(os.path.join(_dd, "s9.json"), "w"))
m.merge_decisions(_st2, _dd, remove=False)
check("decizia instant intră în memorie", (_st2["aprobari"]["s9"]["stare"], os.listdir(_dd)), ("A4", ["s9.json"]))
m.merge_decisions(_st2, _dd)
check("fișierul deciziei e șters la salvare", os.listdir(_dd), [])
m.INSTANT[0] = True
check("cu Cloudflare, nota spune că se aplică imediat", "imediat" in m.channel_card("x", "", []), True)
m.INSTANT[0] = False

# 09.12.2026: webhook-ul botului mutat pe alt program → avertisment în ciorne, o dată la 24 h
class _WA:
    dry = False
    def __init__(self, url): self.url, self.sent = url, []
    def api(self, meth, body): return {"url": self.url}
    def send(self, t, **k): self.sent.append(t); return True
_wa, _sw = _WA("https://x.app.n8n.cloud/webhook/abc"), {}
m.detect_instant(_wa, _sw); m.detect_instant(_wa, _sw)
check("webhook străin: un singur avertisment cu linkul /porneste",
      (len(_wa.sent), "/porneste" in _wa.sent[0], "x.app.n8n.cloud" in _wa.sent[0]), (1, True, True))
_wb = _WA(m.WORKER_URL + "/telegram")
m.detect_instant(_wb, {})
check("webhook-ul programului de aprobări: fără avertisment", (_wb.sent, m.INSTANT[0]), ([], True))
m.INSTANT[0] = False

# 06.12.2026: rulare fără nimic pentru canalul principal → notă în canalul de ciorne, cu motivele
_ev = [{"type": "news", "quiet": "vechi", "stale": "publicată 09.11.2026", "item": {"title": "Dosarul lui Șor - noi.md"}},
       {"type": "news", "quiet": "descoperit", "item": {"title": "x"}},
       {"type": "news", "quiet": True, "item": {"title": "y"}}]
_rep = ["✓ Știri (RO): 34 articole noi văzute, 1 relevante, 21 repetate omise",
        "✓ Telegram · canale publice: 87 postări noi văzute, 3 relevante, 3 repetate omise; canale descoperite: 1"]
_q = m.quiet_run_message(_ev, _rep, "06.12.2026 07:20")
check("nota „nimic nou”: citite, repetări, vechi, neaprobate, doar dosare",
      all(x in _q for x in ("citite: 121", "omise): 24", "vechi readuse de fluxuri (doar în dosare): 1", "09.11.2026",
                            "neaprobate: 1", "doar pentru dosare: 1")), True)

# 08.12.2026: Google News găsește articolul după nume (în text), dar titlul nu numește persoana
_now = m.dt.datetime.now(m.dt.timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000")
_rss = ("<rss><channel>"
        "<item><title>Două moldovence și trei companii din Moldova, sancționate de SUA - NewsMaker</title>"
        "<link>https://nm.md/1</link><guid>g1</guid><pubDate>%s</pubDate><description>NewsMaker</description></item>"
        "<item><title>Două moldovence au câștigat un concurs de dans - NewsMaker</title>"
        "<link>https://nm.md/2</link><guid>g2</guid><pubDate>%s</pubDate><description>NewsMaker</description></item>"
        "<item><title>US sanctions oil network - Reuters</title>"
        "<link>https://r.com/3</link><guid>g3</guid><pubDate>%s</pubDate><description>Reuters</description></item>"
        "</channel></rss>") % (_now, _now, _now)
_fetch2 = m.fetch
m.fetch = lambda url, timeout=60, retries=3: _rss.encode()
_ps = [p for p in persons if p["n"] == 32]
_srcg = {"key": "gn", "label": "Știri", "type": "rss", "per_person": True, "url": "https://news.google.com/rss/search?q={q}"}
_stg = {"rss:gn": {"init": True, "ids": []}}
_evg = m.run_rss(_srcg, m.Matcher(_ps), _stg)[0]
m.fetch = _fetch2
check("Google News după nume: articol despre Moldova și sancțiuni atribuit persoanei căutate",
      sorted(e["item"]["link"] for e in _evg if e.get("persons") == [32]), ["https://nm.md/1"])
# 11.12.2026: în canal doar știrile despre sancțiuni/dosare; învestirea bașcanului (cu Irina Vlah printre invitați) → doar dosar
_rss = ("<rss><channel>"
        "<item><title>La Comrat a avut loc ceremonia de învestire a bașcanului; prezenți Irina Vlah și Ion Ceban</title>"
        "<link>https://a.md/1</link><guid>h1</guid><pubDate>%s</pubDate><description>Agora</description></item>"
        "<item><title>Irina Vlah, citată la procuratură în dosarul finanțării ilegale</title>"
        "<link>https://a.md/2</link><guid>h2</guid><pubDate>%s</pubDate><description>Agora</description></item>"
        "</channel></rss>") % (_now, _now)
m.fetch = lambda url, timeout=60, retries=3: _rss.encode()
_evf = m.run_rss({"key": "rf", "label": "Știri", "type": "rss", "url": "https://x.md/rss"}, mt, {"rss:rf": {"init": True, "ids": []}})[0]
m.fetch = _fetch2
check("canal doar despre sancțiuni: învestirea → doar dosar, dosarul penal → canal",
      sorted((e["item"]["link"], bool(e.get("quiet"))) for e in _evf), [("https://a.md/1", True), ("https://a.md/2", False)])

# 08.12.2026: în canal, știrile sunt grupate pe persoană (cu organizațiile ei), un paragraf, hyperlinkuri în text
_pg = m.Matcher(persons + [{"n": "O09", "name": "Partidul Inima Moldovei", "variants": ["Inima Moldovei"]},
                           {"n": "O08", "name": "Partidul Moldova Mare", "variants": ["Moldova Mare"]},
                           {"n": "O05", "name": "Blocul Victorie", "variants": ["Blocul Victorie"]},
                           {"n": "O02", "name": "Adunarea Populară a Găgăuziei", "variants": ["Adunarea Populară"]}])
_T8 = "Telegram · "
_rows = [  # titlu, persoane, publicație, url, telegram?, descriere
    ("Irina Vlah: „Inima Moldovei” va contesta decizia CEC", [7], "NewsMaker", "https://newsmaker.md/a", 0,
     "Irina Vlah a declarat că partidul va contesta în instanță decizia Comisiei Electorale Centrale."),
    ("„Inima Moldovei” a depus contestație la Curtea de Apel", ["O09"], "Ziarul de Gardă", "https://zdg.md/b", 0,
     "Contestația vizează refuzul înregistrării unor candidați."),
    ("Партия «Сердце Молдовы» заявила о политическом преследовании", ["O09"], "Sputnik Moldova",
     "https://md.sputniknews.ru/c", 0, "Partidul afirmă că este vizat de urmărire politică."),
    ("„Moldova Mare” anunță o cerere la CEDO", ["O08"], _T8 + "Canal5", "https://t.me/canal5_md/1", 1,
     "Partidul spune că a înregistrat o cerere la Curtea Europeană a Drepturilor Omului."),
    ("Ilan Șor, vizat de noi sancțiuni canadiene", [1], "Radio Europa Liberă", "https://moldova.europalibera.org/d", 0,
     "Canada a extins lista persoanelor sancționate pentru ingerințe în Moldova."),
    ("Blocul „Victorie” anunță un miting la Comrat", ["O05"], _T8 + "gagauzreal", "https://t.me/gagauzreal/2", 1,
     "Formațiunea a anunțat un miting pentru duminică."),
    ("Adunarea Populară a Găgăuziei a convocat o ședință", ["O02"], "Nokta", "https://nokta.md/e", 0, ""),
]
_ev8 = []
for _t, _p, _o, _u, _tg, _d in _rows:
    _it = {"title": _t, "link": _u, "outlet": _o, "onest_title": _t, "onest_desc": _d}
    if _tg:
        _it["tg"] = "c"
    _ev8.append({"type": "news", "persons": _p, "item": _it, "rec": {}})
# 09.12.2026: grupurile și știrile din grup merg după importanță (sancțiunile noi ale Canadei, la Radio Europa Liberă,
# trec înaintea contestației „Inima Moldovei”, deși Vlah are mai multe știri)
check("grupare după importanță: Șor + Victorie; Vlah + Inima Moldovei; Furtună + Moldova Mare; Adunarea Populară",
      [(g["key"], g["orgs"], len(g["events"])) for g in m.news_groups(_ev8)],
      [(1, ["O05"], 2), (7, ["O09"], 3), (9, ["O08"], 1), ("O02", [], 1)])
check("în grup: cea mai importantă știre întâi (sancțiunea înaintea mitingului; Sputnik la final)",
      [[e["item"]["link"][-1] for e in g["events"]] for g in m.news_groups(_ev8)][:2], [["d", "2"], ["a", "b", "c"]])
_m8 = m.digest_message(_ev8, "H", "", _pg)
check("fără paragraf Claude: fără „Sursa:”, linkuri în text, marcajele rămân",
      ("Sursa:" in _m8, _m8.count("<a href"), "<b>Irina Vlah · Partidul Inima Moldovei</b>" in _m8,
       "presă de stat rusă" in _m8, _m8.count("neverificat")), (False, 7, True, True, 2))
_par = m.paragraph_html("Irina Vlah a anunțat, potrivit [NewsMaker](0), că partidul contestă decizia CEC, iar "
                        "[Ziarul de Gardă](1) scrie că o face la Curtea de Apel.", {0: _ev8[0], 1: _ev8[1], 2: _ev8[2]}, _pg)
check("paragraful Claude: marcajele devin linkuri; știrea nelegată primește „Vezi și”",
      ('<a href="https://newsmaker.md/a">NewsMaker</a>' in _par, "Vezi și" in _par and "sputniknews" in _par, "[" in _par),
      (True, True, False))

_saved = m._claude_json, os.environ.pop("MONITOR_NO_TRANSLATE", None)
m._claude_json = lambda *a, **k: {"grupuri": [
    {"g": 0, "paragraf": "Canada a extins lista persoanelor sancționate pentru ingerințe în Moldova, inclusiv Ilan Șor, "
                         "potrivit [Radio Europa Liberă](0). Blocul „Victorie”, asociat lui, a anunțat un miting la Comrat "
                         "pentru duminică, scrie [gagauzreal](1)."},
    {"g": 1, "paragraf": "Irina Vlah a declarat că partidul „Inima Moldovei” va contesta în instanță decizia Comisiei "
                         "Electorale Centrale, potrivit [NewsMaker](2). Contestația, care vizează refuzul înregistrării "
                         "unor candidați, a fost depusă la Curtea de Apel, scrie [Ziarul de Gardă](3). Partidul susține "
                         "că este ținta unei urmăriri politice, relatează [Sputnik Moldova](4)."},
    {"g": 2, "paragraf": "Partidul „Moldova Mare”, condus de Victoria Furtună, spune că a înregistrat o cerere împotriva "
                         "Republicii Moldova la Curtea Europeană a Drepturilor Omului, potrivit [Canal5](5)."},
    {"g": 3, "paragraf": "Adunarea Populară a Găgăuziei a convocat o ședință, relatează [Nokta](6)."}]}
_n8 = m.group_apply(_ev8, _pg, {}, {})
m._claude_json = _saved[0]
os.environ["MONITOR_NO_TRANSLATE"] = _saved[1] or "1"
_rav8 = m.rav_block({"riscuri": "Contestarea deciziilor electorale poate fi folosită pentru a prezenta sancțiunile drept persecuție politică.",
                     "amenintari": "Mobilizarea stradală în Găgăuzia, anunțată de un bloc asociat unei persoane sancționate.",
                     "vulnerabilitati": "Informațiile din canalele de Telegram nu sunt confirmate de surse independente."})
_m8 = m.digest_message(_ev8, "🔔 <b>Sancțiuni RM: 7 noutăți</b> · 08.12.2026 22:15", "", _pg, tail=_rav8)
check("cu Claude: un paragraf pe persoană, 7 linkuri în text, marcaje, RAV la final",
      (_n8, _m8.count("<a href"), "Sursa:" in _m8, _m8.count("neverificat"), "presă de stat rusă" in _m8,
       _m8.rstrip().endswith(_rav8.splitlines()[-1])), (4, 7, False, 2, True, True))
with open(os.path.join(os.environ.get("MONITOR_OUTBOX", "/tmp"), "exemplu_grupat.html"), "w", encoding="utf-8") as f:
    f.write(_m8)
_big8 = m.digest_message(_ev8 * 15, "H", "", _pg, tail=_rav8)
check("105 noutăți grupate: tot un mesaj sub limită", m.visible_len(_big8) <= 4096, True)

# 09.12.2026: imaginea celei mai importante știri
check("og:image găsit (și în ordinea content/property), sigla ignorată",
      (m.page_image('<meta property="og:image" content="/img/foto.jpg">', "https://zdg.md/a/b"),
       m.page_image('<meta content="https://x.md/f.png" name="twitter:image">', "https://x.md/"),
       m.page_image('<meta property="og:image" content="https://x.md/logo.png">', "https://x.md/"),
       m.page_image('<a class="tgme_widget_message_photo_wrap" style="background-image:url(\'https://cdn.t.me/p.jpg\')">',
                    "https://t.me/c/1?embed=1")),
      ("https://zdg.md/img/foto.jpg", "https://x.md/f.png", "", "https://cdn.t.me/p.jpg"))
check("tipul imaginii după octeți; postarea Telegram → pagina embed",
      (m.image_kind(b"\xff\xd8\xff\xe0abc"), m.image_kind(b"<html>"), m._tg_post_url("https://t.me/s/canal5_md/77")),
      ("jpg", None, "https://t.me/canal5_md/77?embed=1"))
_td = tempfile.mkdtemp()
with open(os.path.join(_td, "foto.jpg"), "wb") as _f:
    _f.write(b"\xff\xd8\xff\xe0" + b"0" * 20000)
with open(os.path.join(_td, "rel.html"), "w") as _f:
    _f.write(f'<meta property="og:image" content="file://{_td}/foto.jpg">')
with open(os.path.join(_td, "sputnik.html"), "w") as _f:
    _f.write(f'<meta property="og:image" content="file://{_td}/foto.jpg">')
_evi = [{"type": "news", "persons": ["O09"], "rec": {},
         "item": {"title": "Contestație", "link": f"file://{_td}/sputnik.html", "outlet": "Sputnik Moldova"}},
        {"type": "news", "persons": [1], "rec": {},
         "item": {"title": "Ilan Șor, vizat de noi sancțiuni canadiene", "link": f"file://{_td}/rel.html",
                  "outlet": "Radio Europa Liberă", "onest_title": "Ilan Șor, vizat de noi sancțiuni canadiene"}}]
_nl = os.environ.pop("MONITOR_NO_LINKCHECK", None)
_pic = m.main_image(m.news_groups(_evi))
if _nl is not None:
    os.environ["MONITOR_NO_LINKCHECK"] = _nl
check("imaginea vine de la știrea cea mai importantă (nu de la presa de stat rusă)",
      (_pic or {}).get("page"), f"file://{_td}/rel.html")
_out = tempfile.mkdtemp()
_tgp = m.Telegram("", "", True, _out)
_tgp.send_with_photo("🔔 <b>Sancțiuni RM: 1 noutate</b>\nText scurt.", _pic, _pg)
_tgp.send_with_photo("🔔 <b>Sancțiuni RM</b>\n" + "Text lung. " * 200, _pic, _pg)
_log = open(os.path.join(_out, os.listdir(_out)[0]), encoding="utf-8").read().split("────────")
check("text scurt = o fotografie cu textul ca legendă; text lung = fotografie cu titlul știrii, apoi textul",
      (len([x for x in _log if x.strip()]), _log[0].strip().startswith("[fotografie jpg"), "Text scurt" in _log[0],
       "📸 <b>Ilan Șor, vizat de noi sancțiuni canadiene</b>" in _log[1], _log[2].strip().startswith("🔔")),
      (3, True, True, True, True))

# 09.12.2026: TV8 „Суд вынес решение по спору двух молдавских митрополий” a fost publicat sub Plahotniuc doar pentru că
# Google News l-a găsit căutând numele lui (probabil în „Ultimele știri” de pe marginea paginii)
_page_side = ("<html><head><meta property='og:description' content='Curtea Supremă a decis în litigiul dintre Mitropolia "
              "Moldovei și Mitropolia Basarabiei.'></head><body><nav><a>Plahotniuc, la Curtea de Apel</a></nav><h1>Суд вынес "
              "решение по спору двух молдавских митрополий</h1><article><p>Высшая судебная палата вынесла решение по спору "
              "двух митрополий о праве пользования церквями.</p><p>Решение окончательное и обжалованию не подлежит, "
              "сообщили в суде.</p></article><aside><p><a href='/x'>Дело Плахотнюка: новое заседание в Апелляционной "
              "палате</a></p></aside><footer>Плахотнюк</footer></body></html>")
check("textul articolului nu ia numele din meniu, coloana laterală, subsol",
      mt.in_text(m.article_body(_page_side) + " " + m.h1_text(_page_side)), [])
_page_ok = _page_side.replace("о праве пользования церквями.</p>", "о праве пользования церквями. Ранее "
                              "Владимир Плахотнюк финансировал строительство храма.</p>")
check("numele din paragraful articolului contează", mt.in_text(m.article_body(_page_ok)), [17])
_ev_side = {"type": "news", "persons": [17], "rec": {"persons": [17]}, "quiet": False,
            "item": {"title": "Суд вынес решение по спору двух молдавских митрополий", "prin_cautare": True,
                     "corp": m.h1_text(_page_side) + " " + m.article_body(_page_side)}}
_ev_ok = {"type": "news", "persons": [17], "rec": {"persons": [17]}, "quiet": False,
          "item": {"title": "Două dosare noi la Curtea de Apel", "prin_cautare": True, "corp": m.article_body(_page_ok)}}
check("căutare Google: articolul care nu numește persoana e oprit (nici canal, nici dosar)",
      (m.verify_search_hits([_ev_side, _ev_ok], mt), _ev_side["quiet"], _ev_side["persons"], _ev_side["rec"]["persons"],
       _ev_ok["quiet"], _ev_ok["persons"], _ev_ok["item"].get("mentiune_verificata")),
      (1, "fara_mentiune", [], [], False, [17], True))
# plasa: textul scris de Claude spune chiar el că nu e legătură
for _t, _w in [("Din materialul primit nu reies alte detalii despre conținutul hotărârii și nici legătura acesteia cu "
                "Vladimir Plahotniuc.", True),
               ("Mențiunea lui Vladimir Plahotniuc nu are în text o legătură explicată cu hotărârea.", True),
               ("Știrea nu are nicio legătură cu Ilan Șor.", True),
               ("Plahotniuc nu este menționat în articol.", True),
               ("Curtea de Apel a amânat ședința în dosarul lui Vladimir Plahotniuc, potrivit TV8.", False),
               ("Procurorii susțin legătura dintre Șor și rețeaua A7, scrie RISE.", False)]:
    check(f"„nicio legătură” recunoscut: {_t[:50]}", m.says_no_link(_t), _w)
_e1 = {"type": "news", "persons": [17], "rec": {"persons": [17]}, "quiet": False,
       "par": "O instanță a pronunțat o hotărâre în litigiul dintre două mitropolii. Nu reiese legătura cu Vladimir Plahotniuc.",
       "item": {"title": "Instanța a pronunțat o hotărâre în litigiul dintre două mitropolii", "prin_cautare": True}}
_e2 = {"type": "news", "persons": [17], "rec": {"persons": [17]}, "quiet": False, "par": _e1["par"],
       "item": {"title": "Plahotniuc, la Curtea de Apel: ședință amânată"}}
_e3 = {"type": "news", "persons": [1], "rec": {"persons": [1]}, "quiet": False, "fara_legatura": True, "par": "x",
       "item": {"title": "Vremea în weekend la Chișinău"}}
check("plasa: oprește știrea fără legătură, păstrează știrea care numește persoana (fără paragraful suspect)",
      (m.drop_unlinked([_e1, _e2, _e3], mt), _e1["quiet"], _e1["persons"], _e2["quiet"], "par" in _e2, _e3["quiet"]),
      (2, "fara_legatura", [], False, False, "fara_legatura"))

# 11.12.2026: postarea „ca la Monitorul de securitate” — subiecte tematice scurte, linkuri pe cuvinte, RAV, în legendă
for _e in _ev8:
    _e.pop("par", None); _e.pop("fara_legatura", None); _e.pop("quiet", None)
_saved = m._claude_json, os.environ.pop("MONITOR_NO_TRANSLATE", None)
m._claude_json = lambda *a, **k: {
    "subiecte": [
        {"emoji": "🇨🇦", "titlu": "Sancțiuni noi ale Canadei",
         "text": "Canada a [extins lista persoanelor sancționate](0) pentru ingerințe în Moldova, inclusiv Ilan Șor."},
        {"emoji": "⚖️", "titlu": "Inima Moldovei contestă decizia CEC",
         "text": "Irina Vlah a anunțat că partidul [va contesta în instanță](1) refuzul înregistrării unor candidați; "
                 "contestația [a fost depusă](2) la Curtea de Apel. Partidul se declară [ținta unei urmăriri politice](3)."},
        {"emoji": "🗳", "titlu": "Găgăuzia",
         "text": "Blocul „Victorie” a [anunțat un miting](6) la Comrat pentru duminică."},
        {"emoji": "XX", "titlu": "Moldova Mare",
         "text": "Partidul spune că a [înregistrat o cerere la CEDO](9)."}],
    "fara_legatura": [],
    "rav": {"riscuri": "Contestările pot fi folosite pentru a prezenta sancțiunile drept persecuție politică (posibil).",
            "amenintari": "Mobilizare stradală anunțată în Găgăuzia de un bloc asociat lui Ilan Șor (posibilă).",
            "vulnerabilitati": "Nu rezultă din articolele selectate."}}
_subj, _rav9 = m.subject_apply(_ev8, _pg, {}, {})
m._claude_json = _saved[0]
os.environ["MONITOR_NO_TRANSLATE"] = _saved[1] or "1"
check("subiecte: 3 valide (cel cu știre inexistentă e scos), RAV scurt", (len(_subj), bool(_rav9)), (3, True))
_m9 = m.monitor_message(_ev8, "⚖️ <b>Monitorul sancțiunilor RM</b> · 11.12.2026", "\n\n<i>Persoanele fără condamnare "
                        "definitivă sunt prezumate nevinovate.</i>", _pg, _subj, _rav9)
check("format Monitor (11.12): în legendă, linkuri pe cuvinte, fără numele publicației, fără „neverificat”, RAV, fără „încă N”",
      (m.visible_len(_m9) <= m.TG_CAPTION_LIMIT, ">extins lista persoanelor sancționate</a>" in _m9,
       ">NewsMaker</a>" in _m9, "presă de stat rusă" in _m9, "neverificat" in _m9, "<b>Riscuri:</b>" in _m9,
       "Încă 2 noutăți pe site" in _m9), (True, True, False, True, False, True, False))
check("format Monitor: „încă N” doar la cerere (rest_pe_site_canal)",
      "Încă 2 noutăți pe site" in m.monitor_message(_ev8, "H", "", _pg, _subj, _rav9, rest_line=True), True)
check("text fără „}” rătăcit", m.onest_clean("Irina Vlah și Ion Ceban.}"), "Irina Vlah și Ion Ceban.")
# 11.12.2026: formatul „listă” (model RadarPolitic): un rând pe știre, link pe subiect, faptul bold, citatul bold italic
_saved = m._claude_json, os.environ.pop("MONITOR_NO_TRANSLATE", None)
m._claude_json = lambda *a, **k: {
    "randuri": [{"k": 0, "emoji": "🇨🇦", "subiect": "Canada", "text": "a extins lista sancțiunilor, inclusiv Ilan Șor", "citat": False},
                {"k": 1, "emoji": "📢", "subiect": "Irina Vlah", "text": "„Vom contesta decizia în instanță”", "citat": True},
                {"k": 99, "emoji": "⚖️", "subiect": "X", "text": "inexistent", "citat": False}],
    "fara_legatura": [], "rav": {"riscuri": "r", "amenintari": "a", "vulnerabilitati": "v"}}
_lines, _ravl = m.line_apply(_ev8, _pg, {}, {})
m._claude_json = _saved[0]
os.environ["MONITOR_NO_TRANSLATE"] = _saved[1] or "1"
_ml = m.lista_message(_ev8 + [{"type": "list", "text": "t", "line": '🇺🇸 <a href="u">SUA</a> <b>a inclus X</b>'}],
                      "", _pg, _lines, _ravl, "https://t.me/canal")
check("format listă: rânduri cu link pe subiect, bold / bold italic, RAV, 🤝 link, fără blocuri",
      (len(_lines), '>Canada</a> <b>a extins lista sancțiunilor, inclusiv Ilan Șor</b>' in _ml,
       '>Irina Vlah</a>: <b><i>„Vom contesta decizia în instanță”</i></b>' in _ml, "<b>Riscuri:</b>" in _ml,
       _ml.rstrip().endswith("🤝 https://t.me/canal"), _ml.startswith('🇺🇸 <a href="u">SUA</a>'), "neverificat" in _ml),
      (2, True, True, True, True, True, False))
_mf = m.lista_message(_ev8, "", _pg, [], None, "")
check("format listă fără Claude: câte un rând pe știre, link pe publicație, titlul bold",
      (_mf.count("\n\n") + 1, ">Radio Europa Liberă</a>: <b>" in _mf), (len(_ev8), True))
with open(os.path.join(os.environ.get("MONITOR_OUTBOX", "/tmp"), "exemplu_monitor.html"), "w", encoding="utf-8") as f:
    f.write(_m9)
_f9 = m.monitor_message(_ev8 * 10, "H", "", _pg, [], None)
check("fără Claude: subiecte pe persoană, tot în legendă", (m.visible_len(_f9) <= m.TG_CAPTION_LIMIT, "<a href" in _f9),
      (True, True))

print("TOATE TESTELE AU TRECUT" if not fail else f"{fail} TESTE AU EȘUAT")
sys.exit(1 if fail else 0)
