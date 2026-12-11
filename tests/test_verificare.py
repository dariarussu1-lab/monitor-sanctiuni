"""Teste pentru verificarea zilnică fără AI (analiza/verificare_reguli.py) și arhiva postărilor din canal."""
import datetime as dt
import json
import os
import sys
import tempfile

T = tempfile.mkdtemp()
os.environ["MONITOR_DATA"] = os.path.join(T, "data")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import monitor  # noqa: E402
from analiza import verificare_reguli as V  # noqa: E402

monitor.DATA = os.environ["MONITOR_DATA"]
NOW = dt.datetime(2026, 12, 11, 5, 0, tzinfo=dt.timezone.utc)  # 07:00 la Chișinău
fail = []


def check(cond, msg):
    print(("✓ " if cond else "✗ ") + msg)
    if not cond:
        fail.append(msg)


# arhiva postărilor: monitorul scrie textul fiecărui mesaj din canal
monitor.arhiveaza_postari(['🔔 <b>Sancțiuni</b>\n<a href="https://news.google.com/rss/articles/CBMiXYZ">ZdG</a> '
                           'și <a href="https://zdg.md/a?x=1&amp;amp;y=2">ZdG</a>'],
                          now=dt.datetime(2026, 12, 10, 22, 15))
monitor.arhiveaza_postari(['Din nou <a href="https://zdg.md/a?x=1&amp;amp;y=2">ZdG</a>\n'
                           'Это длинная фраза на русском языке, которая осталась без перевода в канале'],
                          now=dt.datetime(2026, 12, 11, 7, 15))
arh = os.path.join(monitor.DATA, "postari", "2026-12.jsonl")
check(os.path.exists(arh) and len(open(arh, encoding="utf-8").read().splitlines()) == 2, "arhiva postărilor are 2 rânduri")

# dosar cu probleme: titlu în rusă (de 2 zile), link &amp;, aceeași știre de două ori
os.makedirs(os.path.join(monitor.DATA, "mentiuni"))
with open(os.path.join(monitor.DATA, "mentiuni", "01-test.json"), "w", encoding="utf-8") as f:
    json.dump([
        {"data": "2026-12-09", "titlu": "Санкции против Шора продлены на год", "link": "https://a.md/1"},
        {"data": "2026-12-11", "titlu": "Новость сегодня, перевод ещё будет", "link": "https://a.md/2"},
        {"data": "2026-12-10", "titlu": "Știre cu link stricat", "link": "https://b.md/x?a=1&amp;b=2"},
        {"data": "2026-12-10", "titlu": "Aceeași știre importantă despre sancțiuni UE", "link": "https://c.md/1"},
        {"data": "2026-12-10", "titlu": "Aceeași știre importantă despre sancțiuni UE", "link": "https://c.md/1"},
        {"data": "2026-11-01", "titlu": "Старое", "link": "https://old.md/1"},
    ], f, ensure_ascii=False)

state = {"last_run": "2026-12-10T08:00:00+00:00", "rss:gol": {"init": True, "ids": []},
         "list:eu": {"a": 1}, "claude_cost": {"2026-12": 2.2}}
cfg = {"claude_buget_lunar_usd": 2.5, "cron_key_expires": "2027-01-05",
       "sources": [{"key": "gol", "type": "rss", "label": "Flux gol"},
                   {"key": "eu", "type": "sanctions_list", "label": "UE", "expect_min": 25},
                   {"key": "oprit", "type": "rss", "enabled": False}]}
for nume, obj in (("state.json", state), ("config.json", cfg)):
    with open(os.path.join(T, nume), "w", encoding="utf-8") as f:
        json.dump(obj, f)
env = {"MONITOR_DATA": monitor.DATA, "VERIF_STATE": os.path.join(T, "state.json"),
       "VERIF_CONFIG": os.path.join(T, "config.json"), "VERIF_MEMORIE": os.path.join(T, "memorie.json"),
       "TESTE_OK": "0", "SITE_OK": "1"}
runs = [{"name": "monitor-sanctiuni", "created_at": "2026-12-10T20:15:30Z", "conclusion": "failure", "html_url": "u1"},
        {"name": "monitor-sanctiuni", "created_at": "2026-12-08T20:15:30Z", "conclusion": "failure", "html_url": "u0"},
        {"name": "verificare", "created_at": "2026-12-10T20:15:30Z", "conclusion": "success", "html_url": "u2"}]
prs = [{"number": 7, "title": "Vechi", "created_at": "2026-12-05T10:00:00Z", "html_url": "p7"},
       {"number": 8, "title": "Nou", "created_at": "2026-12-11T01:00:00Z", "html_url": "p8"}]

P, mem, mem_path, noi, rep, rez, n, _, _ = V.ruleaza(root=T, now=NOW, env=env, runs=runs, prs=prs)
grupuri = {p["grup"] for p in noi}
texte = "\n".join(p["text"] for p in P.lista)
check(n == 2, "2 postări din canal verificate")
check(V.GRUPURI["google-nedecodat"] in grupuri, "link Google News nedecodat în canal")
check(V.GRUPURI["link-amp"] in grupuri, "link cu &amp; (dosar și canal)")
check(V.GRUPURI["dublura-canal"] in grupuri, "aceeași știre publicată de două ori în canal")
check(V.GRUPURI["dublura-dosar"] in grupuri, "aceeași știre de două ori în dosar")
check("Санкции против" in texte and "перевод ещё будет" not in texte and "Старое" not in texte,
      "titlu în rusă: semnalat după o zi, nu cel de azi, nu cel vechi")
check("осталась без перевода" in texte, "rând în rusă în postarea din canal")
check(any(p["cheie"] == "teste-pica" for p in noi) and not any(p["cheie"] == "site-nu-se-construieste" for p in noi),
      "testele care pică sunt semnalate, site-ul bun nu")
check(sum(p["grup"] == "Rulări eșuate în GitHub Actions" for p in noi) == 1 and "u1" in texte and "u0" not in texte,
      "doar rulările eșuate din ultimele 26 de ore")
check("Monitorul nu a mai rulat de 21 ore" in texte, "monitor oprit de >13 ore")
check("Flux gol" in texte and "sub minimul" in texte and "oprit" not in texte.lower().replace("monitorul", ""),
      "sursă goală și listă sub minim; sursa oprită ignorată")
check("88%" in texte, "buget Claude ≥80% semnalat")
check("#7" in texte and "#8" not in texte, "PR deschis de peste 2 zile")
msg = V.mesaj(noi, rep, rez, NOW)
check(msg.startswith("🔎 Verificare automată (fără AI) — 07:00, 11.12.2026") and "Probleme noi" in msg, "mesajul are antet")
monitor.save_json(mem_path, mem)

# a doua rulare, aceleași probleme: nimic nou → nu se trimite nimic
P2, mem2, _, noi2, rep2, rez2, *_ = V.ruleaza(root=T, now=NOW + dt.timedelta(hours=24), env=env, runs=runs, prs=prs)
check([p["text"] for p in noi2] == ["01-test: „Новость сегодня, перевод ещё будет” (11.12)"] and not rep2 and not rez2,
      "a doua zi: doar titlul rămas netradus după o zi e nou; restul nu se retrimite (memoria)")
monitor.save_json(mem_path, mem2)
lc = V.mesaj_la_cerere(P2, noi2, rez2, NOW)
check(lc.startswith("🔎 Verificare la cerere") and "🆕" in lc and "Probleme deschise" in lc,
      "la cerere: răspunde mereu, cu problemele deschise și cele noi marcate")
check("Nicio problemă" in V.mesaj_la_cerere(V.Probleme(), [], [], NOW), "la cerere, fără probleme: „Nicio problemă găsită”")

# testele trec din nou → „rezolvat”; după 7 zile problemele rămase se reamintesc
env["TESTE_OK"] = "1"
P3, mem3, _, noi3, rep3, rez3, *_ = V.ruleaza(root=T, now=NOW + dt.timedelta(days=8), env=env, runs=runs, prs=prs)
check(any("teste" in r["text"].lower() for r in rez3), "testele reparate apar la „Rezolvate”")
check(any(p["cheie"].startswith("cheie-cron") for p in rep3) and not any(p["eveniment"] for p in rep3), "după 7 zile, problemele rămase se reamintesc")
check("Rezolvate" in V.mesaj(noi3, rep3, rez3, NOW), "mesajul are secțiunea „Rezolvate”")

import shutil  # noqa: E402
shutil.rmtree(T, ignore_errors=True)
if fail:
    print(f"\n{len(fail)} verificări au picat")
    sys.exit(1)
print("\nToate verificările au trecut.")
