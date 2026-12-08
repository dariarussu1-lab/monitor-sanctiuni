"""Teste offline pentru Monitorul de securitate națională (fără internet, fără Telegram, fără Claude).
Lucrează doar într-un folder temporar: nu atinge santinela/state/ și nici outbox/."""
import datetime as dt
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="santinela-test-")
os.environ["SANTINELA_STATE"] = os.path.join(TMP, "state")
os.environ["MONITOR_OUTBOX"] = os.path.join(TMP, "outbox")
os.environ.pop("TELEGRAM_BOT_TOKEN", None)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import santinela as s  # noqa: E402

fail = 0


def check(what, got, want):
    global fail
    ok = got == want
    fail += not ok
    print(("✓ " if ok else "✗ ") + what + ("" if ok else f": am primit {got!r}, așteptam {want!r}"))


def outbox():
    d = os.environ["MONITOR_OUTBOX"]
    return "".join(open(os.path.join(d, f), encoding="utf-8").read() for f in sorted(os.listdir(d))) if os.path.isdir(d) else ""


cfg = s.cfg_load()
NOW = dt.datetime(2026, 12, 8, 4, 30, tzinfo=dt.timezone.utc)  # 06:30 la Chișinău


def rfc(hours_ago):
    return (NOW - dt.timedelta(hours=hours_ago)).strftime("%a, %d %b %Y %H:%M:%S +0000")


def item(title, link, desc, hours_ago=1, date=True):
    d = f"<pubDate>{rfc(hours_ago)}</pubDate>" if date else ""
    return f"<item><title>{title}</title><link>{link}</link><description>{desc}</description>{d}</item>"


FEED = os.path.join(TMP, "feed.xml")
with open(FEED, "w", encoding="utf-8") as f:
    f.write("<?xml version='1.0' encoding='utf-8'?><rss><channel>" + "".join([
        item("Drone deasupra Moldovei", "https://www.zdg.md/drona?utm_source=x",
             "Poliția de frontieră a semnalat o dronă lângă Prut, în Republica Moldova."),
        item("Drone deasupra Moldovei", "https://zdg.md/drona/",
             "Poliția de frontieră a semnalat o dronă lângă Prut, în Republica Moldova. Text mai lung, aceeași știre."),
        item("Atac cibernetic la Chișinău", "https://nou-site.md/atac", "Un atac cibernetic a vizat instituții din Chișinău."),
        item("Știre veche despre armată", "https://zdg.md/veche", "Armata națională a Moldovei, exercițiu militar.", hours_ago=30),
        item("Fără dată: dronă la Bălți", "https://zdg.md/fara-data", "O dronă la Bălți, Moldova.", date=False),
        item("Fotbal la Chișinău", "https://zdg.md/fotbal", "Meci de fotbal la Chișinău, Moldova."),
        item("Dronă în Polonia", "https://zdg.md/polonia", "O dronă a căzut în Polonia, militar."),
    ]) + "</channel></rss>")
s.FEEDS = os.path.join(TMP, "feeds.txt")
with open(s.FEEDS, "w", encoding="utf-8") as f:
    f.write(f"# test\nfile://{FEED}\nfile://{TMP}/lipsa.xml\n")
_known = s.known_domains
s.known_domains = lambda: _known() | {"zdg.md"}  # fluxul local (file://) nu are domeniu; în realitate zdg.md e în feeds.txt

# 1. normalizare și termeni
check("diacritice ignorate", s.has_term(s.norm("Securitatea NAȚIONALĂ a Chişinăului"), ["securitatea nationala"]), True)
check("doar cuvinte întregi", s.has_term(s.norm("militarizare"), ["militar"]), False)
check("URL canonic", s.canonical_url("https://www.zdg.md/drona/?utm_source=x&id=2#a"), "https://zdg.md/drona?id=2")

# 2. colectare: fereastra de 24 de ore, dată obligatorie, filtre, duplicate, flux căzut
arts, failures = s.collect(s.all_feeds(), cfg, NOW)
check("articole păstrate", sorted(a["url"] for a in arts), ["https://nou-site.md/atac", "https://zdg.md/drona/"])
check("dintre duplicate rămâne rezumatul mai lung", any("mai lung" in a["summary"] for a in arts), True)
check("fluxul lipsă e raportat", [u for u, _ in failures], [f"file://{TMP}/lipsa.xml"])

# 3. validare și randare
for i, a in enumerate(arts, start=1):
    a["id"], a["level"] = i, "A3"
by_id = {a["id"]: a for a in arts}
GOOD = {"no_news": False,
        "subjects": [{"emoji": "✈️", "title": "Dronă <lângă> Prut",
                      "items": [{"article_id": 1, "statement": "ZdG relatează că o dronă a fost semnalată."},
                                {"article_id": 99, "statement": "inventat"}]}],
        "rav": {"riscuri": "Posibile incidente.", "amenintari": "Posibilă.", "vulnerabilitati": s.RAV_EMPTY}}
text, cited = s.render(GOOD, by_id, cfg)
check("HTML escapat", "Dronă &lt;lângă&gt; Prut" in text, True)
check("ID inexistent ignorat", "inventat" in text, False)
check("articole citate", [a["id"] for a in cited], [1])
for bad, why in [({"subjects": [{"title": "x", "items": [{"article_id": 99, "statement": "y"}]}], "rav": GOOD["rav"]}, "ID-uri"),
                 (dict(GOOD, rav={"riscuri": "a", "amenintari": "", "vulnerabilitati": "c"}), "RAV"),
                 (dict(GOOD, subjects=[dict(GOOD["subjects"][0], title="x" * 1000)]), "caractere")]:
    try:
        s.render(bad, by_id, cfg)
        check(f"respins ({why})", False, True)
    except s.BulletinError as e:
        check(f"respins ({why})", why in str(e), True)
by_id[1]["level"] = "A4"
check("sursă A4 → (neconfirmat)", "semnalată (neconfirmat)." in s.render(GOOD, by_id, cfg)[0], True)
by_id[1]["level"] = "A3"

# 4. configurare Telegram
check("token lipsă", any("TELEGRAM_BOT_TOKEN" in p for p in s.telegram_problems(cfg, "")), True)
check("token de alt bot", any("nu aparține" in p for p in s.telegram_problems(cfg, "111:abc")), True)
check("configurația reală e validă", s.telegram_problems(cfg, cfg["bot_id"] + ":abc"), [])
check("ciornele nu pot ajunge în canalul public",
      bool(s.telegram_problems(dict(cfg, admin_chat_id=cfg["telegram_chat_id"]), cfg["bot_id"] + ":abc")), True)

# 5. rularea zilnică: ciornă + propunere de sursă; a doua încercare a modelului după respingere
with open(os.path.join(TMP, "llm.json"), "w", encoding="utf-8") as f:
    json.dump([{"no_news": False, "subjects": [], "rav": {}}, GOOD], f)
os.environ["SANTINELA_FAKE_LLM"] = os.path.join(TMP, "llm.json")
check("rularea reușește", s.run(cfg, tg_dry=True, now=NOW), 0)
drafts = s.records("ciorne")
check("o ciornă creată", len(drafts), 1)
tok = next(iter(drafts))
check("ciorna are imaginea articolului principal", drafts[tok]["imagine"], "https://zdg.md/drona/")
props = s.records("propuneri")
check("sursă nouă propusă", [p["domeniu"] for p in props.values()], ["nou-site.md"])
check("butoanele ciornei", f"[✅ Publică] [❌ Respinge]" in outbox(), True)
check("alerta pentru fluxul căzut", "fluxuri RSS nu mai răspund" in outbox(), True)
check("fără ciornă dublă pentru aceleași articole", (s.run(cfg, tg_dry=True, now=NOW), len(s.records("ciorne"))), (0, 1))

# 6. aprobarea: o singură publicare
check("publicare", s.apply(tok, "pub", "Daria", cfg, tg_dry=True, now=NOW), "publicat")
check("a doua apăsare nu mai publică", s.apply(tok, "pub", "Daria", cfg, tg_dry=True, now=NOW), "ciorna a fost deja decisă")
check("URL-urile publicate sunt memorate", s.published_urls(), {"https://zdg.md/drona"})

# 7. a doua zi: știrea publicată nu mai intră; ciorna veche expiră
with open(os.environ["SANTINELA_FAKE_LLM"], "w", encoding="utf-8") as f:
    json.dump([dict(GOOD, subjects=[dict(GOOD["subjects"][0], items=[{"article_id": 1, "statement": "Atac."}])])], f)
s._FAKE.clear()
later = NOW + dt.timedelta(hours=2)
check("a doua rulare", s.run(cfg, tg_dry=True, now=later), 0)
tok2 = max(s.records("ciorne"))
check("doar știrea nepublicată", s.records("ciorne")[tok2]["articole"], ["https://nou-site.md/atac"])
check("ciornă expirată", s.apply(tok2, "pub", "", cfg, tg_dry=True, now=later + dt.timedelta(hours=31)), "expirat")

# 8. sursa nouă: aprobare cu nivel și flux găsit automat
s.find_feed = lambda domain: f"https://{domain}/feed/"
ptok = next(k for k, p in props.items() if p["domeniu"] == "nou-site.md")
check("sursă aprobată", s.apply(ptok, "A2", "Daria", cfg, tg_dry=True, now=NOW), "A2")
check("fluxul sursei intră în colectare", "https://nou-site.md/feed/" in s.all_feeds(), True)
check("nivelul aprobat e folosit", s.source_level("https://nou-site.md/x"), "A2")

print(f"\n{'Toate testele au trecut.' if not fail else f'{fail} teste au eșuat.'}")
sys.exit(1 if fail else 0)
