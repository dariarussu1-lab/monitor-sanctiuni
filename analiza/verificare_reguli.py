"""Verificarea zilnică FĂRĂ inteligență artificială (gratuită, pe GitHub Actions).

Face prin reguli fixe verificările din docs/ANALIZA_AUTOMATA.md care nu cer judecată:
  1. rulările GitHub Actions eșuate în ultimele 26 de ore și monitorul oprit (nu a mai rulat de >13 ore);
  2. testele offline și construirea site-ului (rezultatul vine de la workflow, în TESTE_OK / SITE_OK);
  3. știrile intrate în dosare (data/mentiuni) în ultimele 4 zile: linkuri cu „&amp;”, linkuri Google News nedecodate,
     titluri rămase în rusă după o zi, traduceri tăiate, aceeași știre de două ori în același dosar;
  4. textul postărilor din canalul public (arhiva data/postari/, scrisă de monitor): aceleași probleme, plus
     aceeași știre (același link) publicată de două ori în 3 zile și mesaje prea lungi pentru Telegram;
  5. starea surselor (state/state.json): surse pornite care n-au adus niciodată nimic, liste oficiale sub minimul
     așteptat, bugetul lunar Claude aproape consumat;
  6. pull request-uri deschise de peste 2 zile (de îmbinat sau de închis);
  7. linkurile moarte din data/rapoarte/linkuri.md.

Memoria (state/verificare_reguli.json): fiecare problemă are o cheie stabilă. O problemă e trimisă în canalul de
ciorne o singură dată, apoi reamintită doar după 7 zile dacă persistă; când dispare, se trimite „rezolvat”.
Raportul complet al fiecărei zile: data/rapoarte/verificare/AAAA-LL-ZZ.md. Dacă nu e nimic nou, nu se trimite nimic.

Rulare locală (fără trimitere): python3 -I analiza/verificare_reguli.py --dry-run
La cerere (răspunde mereu, cu toate problemele deschise): --la-cerere
"""
import datetime as dt
import glob
import hashlib
import html
import json
import os
import re
import sys
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import monitor  # noqa: E402

REPETA_ZILE = 7
MAX_EXEMPLE = 3


def cheie(*parti):
    return "-".join(re.sub(r"[^a-z0-9]+", "-", monitor.norm(str(p))).strip("-")[:40] for p in parti if p)


def h(s):
    return hashlib.sha1(str(s).encode()).hexdigest()[:8]


class Probleme:
    """Lista problemelor găsite. „grup” adună problemele de același fel într-un singur punct din mesaj."""

    def __init__(self):
        self.lista = []  # {cheie, grup, text, info}

    def add(self, k, grup, text, info=False, eveniment=False):
        """eveniment=True: ceva ce s-a întâmplat o dată (o rulare eșuată, o știre publicată greșit). Nu are „rezolvat”:
        cheia rămâne în memorie 14 zile, ca să nu fie trimisă din nou, apoi se uită."""
        if not any(p["cheie"] == k for p in self.lista):
            self.lista.append({"cheie": k, "grup": grup, "text": text, "info": info, "eveniment": eveniment})


# ───────────── 1. GitHub Actions ─────────────

def gh_get(path):
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "dariarussu1-lab/monitor-sanctiuni")
    if not token:
        return None
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/{path}",
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def verifica_actions(P, now, runs=None):
    if runs is None:
        try:
            runs = (gh_get("actions/runs?per_page=60") or {}).get("workflow_runs")
        except Exception as e:  # noqa: BLE001
            P.add("gh-api-indisponibil", "Verificare", f"Nu am putut citi rulările GitHub Actions ({e}).", info=True)
            return
    if runs is None:
        P.add("gh-fara-cheie", "Verificare", "Rulările GitHub Actions nu au fost verificate (lipsește GH_TOKEN).", info=True)
        return
    esuate = {}
    for r in runs:
        t = dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
        if now - t > dt.timedelta(hours=26) or r.get("conclusion") not in ("failure", "timed_out", "startup_failure"):
            continue
        esuate.setdefault(r.get("name") or "?", []).append(r)
    for nume, rr in esuate.items():
        ultima = max(rr, key=lambda r: r["created_at"])
        ora = monitor.local(dt.datetime.fromisoformat(ultima["created_at"].replace("Z", "+00:00"))).strftime("%d.%m %H:%M")
        P.add(cheie("actions", nume, ultima["created_at"][:10]), "Rulări eșuate în GitHub Actions",
              f"„{nume}”: {len(rr)} {'rulare eșuată' if len(rr) == 1 else 'rulări eșuate'}, ultima la {ora} — {ultima.get('html_url', '')}",
              eveniment=True)


def verifica_oprit(P, state, now, max_ore=13):
    last = state.get("last_run")
    if not last:
        return
    ore = (now - dt.datetime.fromisoformat(last)).total_seconds() / 3600
    if ore > max_ore:
        P.add(cheie("monitor-oprit", last[:13]), "Monitorul",
              f"Monitorul nu a mai rulat de {ore:.0f} ore (ultima rulare: "
              f"{monitor.local(dt.datetime.fromisoformat(last)).strftime('%d.%m %H:%M')}). Verificați cron-job.org (GHID_CRON.md).")


# ───────────── 2. teste și site ─────────────

def verifica_teste(P, env):
    for var, nume, k in (("TESTE_OK", "Testele offline ale monitorului pică", "teste-pica"),
                         ("SITE_OK", "Site-ul nu se mai construiește (site/build.py)", "site-nu-se-construieste")):
        v = env.get(var)
        if v is not None and v != "1":
            detaliu = ""
            log = env.get(var.replace("_OK", "_LOG"))
            if log and os.path.exists(log):
                with open(log, encoding="utf-8", errors="replace") as f:
                    rand = [r.strip() for r in f.read().splitlines() if r.strip()]
                detaliu = f" Ultimul rând din jurnal: {rand[-1][:160]}" if rand else ""
            P.add(k, "Teste și site", nume + "." + detaliu)


# ───────────── 3–4. texte: dosare și postări ─────────────

GNEWS = re.compile(r"https?://news\.google\.com/(rss/)?articles/", re.I)


def probleme_titlu(titlu, orig=""):
    out = []
    if monitor.is_cyrillic(titlu):
        out.append("netradus")
    elif orig and titlu and monitor.looks_cut(titlu, orig):
        out.append("traducere-taiata")
    return out


def probleme_link(link):
    out = []
    if "&amp;" in (link or ""):
        out.append("link-amp")
    if GNEWS.search(link or ""):
        out.append("google-nedecodat")
    return out


GRUPURI = {
    "netradus": "Titluri rămase în rusă",
    "traducere-taiata": "Traduceri tăiate sau cu text străin",
    "link-amp": "Linkuri stricate („&amp;”)",
    "google-nedecodat": "Linkuri Google News nedecodate (nu duc direct la publicație)",
    "dublura-dosar": "Aceeași știre de două ori în același dosar",
    "dublura-canal": "Aceeași știre publicată de două ori în canal",
    "mesaj-lung": "Mesaje prea lungi pentru Telegram",
    "text-cod": "Cod HTML vizibil în postare",
}


def verifica_dosare(P, data_dir, now, zile=4):
    azi = monitor.local(now).date()
    for path in sorted(glob.glob(os.path.join(data_dir, "mentiuni", "*.json"))):
        pid = os.path.basename(path)[:-5]
        try:
            items = monitor.load_json(path, []) or []
        except ValueError:
            P.add(cheie("dosar-json", pid), "Dosare", f"Dosarul {pid}.json nu se poate citi (JSON stricat).")
            continue
        vazute = {}
        for it in items:
            try:
                d = dt.date.fromisoformat((it.get("data") or "")[:10])
            except ValueError:
                continue
            varsta = (azi - d).days
            if varsta > zile:
                continue
            titlu, link = it.get("titlu") or it.get("title") or "", it.get("link") or ""
            ex = f"{pid}: „{titlu[:90]}” ({d.strftime('%d.%m')})"
            tipuri = probleme_titlu(titlu, it.get("titlu_original", "")) + probleme_link(link)
            if varsta < 1:  # traducerea se mai reîncearcă la rulările următoare: semnalăm doar după o zi
                tipuri = [t for t in tipuri if t != "netradus"]
            for tip in tipuri:
                P.add(cheie(tip, pid, h(link or titlu)), GRUPURI[tip], ex, eveniment=True)
            nt = monitor.norm(titlu)
            for kk in filter(None, (link, nt if len(nt) > 25 else "")):
                if kk in vazute:
                    P.add(cheie("dublura-dosar", pid, h(kk)), GRUPURI["dublura-dosar"], ex, eveniment=True)
                vazute[kk] = 1


HREF = re.compile(r'href="([^"]+)"')


def text_vizibil(t):
    return html.unescape(re.sub(r"<[^>]+>", "", t or ""))


def citeste_postari(data_dir, now, ore):
    out = []
    for path in sorted(glob.glob(os.path.join(data_dir, "postari", "*.jsonl")))[-2:]:
        with open(path, encoding="utf-8") as f:
            for rand in f:
                try:
                    p = json.loads(rand)
                    ts = dt.datetime.strptime(p["ts"], "%Y-%m-%d %H:%M")
                except (ValueError, KeyError):
                    continue
                if monitor.local(now).replace(tzinfo=None) - ts <= dt.timedelta(hours=ore):
                    out.append(p)
    return out


def verifica_postari(P, data_dir, now):
    recente = citeste_postari(data_dir, now, 26)
    if not recente:
        return 0
    trei_zile = citeste_postari(data_dir, now, 72)
    for p in recente:
        t, ora = p["text"], p["ts"][5:].replace("-", ".")
        vis = text_vizibil(t)
        prim = vis.strip().splitlines()[0][:70] if vis.strip() else ""
        if len(vis) > 4096:
            P.add(cheie("mesaj-lung", p["ts"]), GRUPURI["mesaj-lung"], f"postarea de la {ora}: {len(vis)} caractere", eveniment=True)
        if re.search(r"&(amp|lt|gt|quot);|</?(b|i|a)\b", vis):
            P.add(cheie("text-cod", p["ts"]), GRUPURI["text-cod"], f"postarea de la {ora} („{prim}”)", eveniment=True)
        for link in HREF.findall(t):
            link = html.unescape(link)
            for tip in probleme_link(link):
                P.add(cheie(tip, "canal", h(link)), GRUPURI[tip], f"postarea de la {ora}: {link[:100]}", eveniment=True)
        for rand in vis.splitlines():
            if len(rand) > 40 and monitor.is_cyrillic(rand):
                P.add(cheie("netradus", "canal", h(rand)), GRUPURI["netradus"], f"postarea de la {ora}: „{rand[:90]}”", eveniment=True)
    # aceeași știre (același link) în două postări diferite din ultimele 3 zile
    prima = {}
    for p in sorted(trei_zile, key=lambda p: p["ts"]):
        for link in set(html.unescape(x) for x in HREF.findall(p["text"])):
            if "t.me/" in link or "/monitor-sanctiuni" in link:
                continue
            if link in prima and prima[link] != p["ts"] and p in recente:
                P.add(cheie("dublura-canal", h(link)), GRUPURI["dublura-canal"],
                      f"{link[:90]} (publicată la {prima[link][5:]} și din nou la {p['ts'][5:]})", eveniment=True)
            prima.setdefault(link, p["ts"])
    return len(recente)


# ───────────── 5. surse și buget ─────────────

def verifica_surse(P, state, cfg, now):
    for s in cfg.get("sources", []):
        if s.get("enabled") is False:
            continue
        prefix = {"rss": "rss", "telegram": "rss", "page": "page", "sanctions_list": "list"}.get(s.get("type"), "?")
        st = state.get(f"{prefix}:{s['key']}")
        if st is None:
            continue
        n = len(st.get("ids", st.get("lines", []))) if isinstance(st, dict) and ("ids" in st or "lines" in st) else len(st)
        if s.get("type") == "sanctions_list" and s.get("expect_min") and n < s["expect_min"]:
            P.add(cheie("lista-sub-minim", s["key"]), "Surse",
                  f"Lista „{s.get('label', s['key'])}” are {n} intrări în memorie, sub minimul așteptat ({s['expect_min']}).")
        elif n == 0:
            P.add(cheie("sursa-goala", s["key"]), "Surse",
                  f"Sursa „{s.get('label', s['key'])}” e pornită, dar n-a adus niciodată nimic (posibil adresă greșită).")
    for label, cand in (state.get("source_errors") or {}).items():
        P.add(cheie("sursa-eroare", label), "Surse (deja semnalate de monitor)",
              f"„{label}” are erori (ultima semnalare {cand[:10]}).", info=True)
    luna = monitor.local(now).strftime("%Y-%m")
    cost, buget = (state.get("claude_cost") or {}).get(luna, 0), float(cfg.get("claude_buget_lunar_usd", 3.0))
    if buget and cost >= 0.8 * buget:
        P.add(cheie("buget-claude", luna), "Costuri",
              f"Bugetul lunar Claude pentru text e consumat {cost / buget:.0%} ({cost:.2f} $ din {buget:.2f} $); "
              "la plafon monitorul trece singur pe Haiku.")
    exp = cfg.get("cron_key_expires")
    if exp:
        zile = (dt.date.fromisoformat(exp) - monitor.local(now).date()).days
        if zile <= 30:
            P.add(cheie("cheie-cron", exp), "Automatizare",
                  f"Cheia GitHub pentru cron-job.org expiră peste {zile} zile ({exp}). Vezi GHID_CRON.md, partea A.")


# ───────────── 6. PR-uri, 7. linkuri ─────────────

def verifica_pr(P, now, prs=None):
    if prs is None:
        try:
            prs = gh_get("pulls?state=open&per_page=50")
        except Exception:  # noqa: BLE001
            return
    for pr in prs or []:
        t = dt.datetime.fromisoformat(pr["created_at"].replace("Z", "+00:00"))
        zile = (now - t).days
        if zile >= 2:
            P.add(cheie("pr-deschis", pr["number"]), "Pull request-uri care așteaptă",
                  f"#{pr['number']} „{pr['title'][:80]}” e deschis de {zile} zile — {pr['html_url']}")


def text_continut(root):
    """Tot textul din site/continut (JSON, fișe HTML): un link mort deja înlocuit nu mai apare aici."""
    parti = []
    for path in glob.glob(os.path.join(root, "site", "continut", "**", "*"), recursive=True):
        if path.endswith((".json", ".html", ".md")) and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                parti.append(f.read())
    return html.unescape("\n".join(parti))


def verifica_linkuri(P, data_dir, root=HERE):
    path = os.path.join(data_dir, "rapoarte", "linkuri.md")
    if not os.path.exists(path):
        return
    continut = text_continut(root)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"## Moarte[^\n]*\n(.*?)(\n## |\Z)", text, re.S)
    data = (re.search(r"\((\d{4}-\d\d-\d\d)\)", text) or [None, ""])[1]
    for rand in (m.group(1) if m else "").splitlines():
        if rand.startswith("- "):
            url = rand[2:].split(" ", 1)[0]
            if re.search(r"facebook\.com|youtube\.com|instagram\.com|tiktok\.com|x\.com", url):
                continue  # rețelele sociale se verifică în browser
            if html.unescape(url) not in continut:
                continue  # înlocuit între timp (raportul e mai vechi decât corectura)
            P.add(cheie("link-mort", h(url)), f"Linkuri moarte în fișe/biografii (raport {data})", rand[2:][:180])


# ───────────── memorie, raport, mesaj ─────────────

def decide(P, memorie, now):
    """Întoarce (noi, reamintite, rezolvate) și actualizează memoria."""
    prob = memorie.setdefault("probleme", {})
    iso = now.strftime("%Y-%m-%dT%H:%MZ")
    noi, rep = [], []
    active = {p["cheie"] for p in P.lista if not p["info"]}
    for p in P.lista:
        if p["info"]:
            continue
        m = prob.get(p["cheie"])
        if not m:
            prob[p["cheie"]] = {"prima": iso, "trimisa": iso, "grup": p["grup"], "text": p["text"],
                                "eveniment": p["eveniment"]}
            noi.append(p)
        elif p["eveniment"]:
            continue  # un eveniment se trimite o singură dată
        elif now - dt.datetime.strptime(m["trimisa"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc) \
                >= dt.timedelta(days=REPETA_ZILE):
            m["trimisa"] = iso
            rep.append(p)
    rez = []
    for k in list(prob):
        if k in active:
            continue
        if prob[k].get("eveniment"):
            prima = dt.datetime.strptime(prob[k]["prima"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
            if now - prima > dt.timedelta(days=14):
                del prob[k]  # uitat în liniște: nu mai poate reapărea (iese din fereastra verificată)
            continue
        rez.append(prob.pop(k))
    memorie["ultima_rulare"] = iso
    return noi, rep, rez


def pe_grupuri(lista):
    g = {}
    for p in lista:
        g.setdefault(p["grup"], []).append(p["text"])
    return g


def mesaj(noi, rep, rez, now):
    if not (noi or rep or rez):
        return ""
    rows = [f"🔎 Verificare automată (fără AI) — {monitor.local(now).strftime('%H:%M, %d.%m.%Y')}"]
    for titlu, lst in (("🔴 Probleme noi", noi), ("🔁 Încă nerezolvate (după 7 zile)", rep)):
        if not lst:
            continue
        rows.append(f"\n{titlu}")
        for grup, texte in pe_grupuri(lst).items():
            rows.append(f"• {grup} ({len(texte)}):")
            rows += [f"   – {t}" for t in texte[:MAX_EXEMPLE]]
            if len(texte) > MAX_EXEMPLE:
                rows.append(f"   … și încă {len(texte) - MAX_EXEMPLE} (în raportul zilei)")
    if rez:
        rows.append(f"\n✅ Rezolvate de la ultima verificare: {len(rez)}")
        rows += [f"   – {grup}: {len(t)}" for grup, t in pe_grupuri(rez).items()]
    rows.append("\nRaportul complet: data/rapoarte/verificare/" + monitor.local(now).strftime("%Y-%m-%d") + ".md")
    return "\n".join(rows)


def mesaj_la_cerere(P, noi, rez, now):
    """La cerere: mereu un răspuns — toate problemele încă deschise (cele noi marcate 🆕), plus ce s-a rezolvat."""
    active = [p for p in P.lista if not p["info"]]
    rows = [f"🔎 Verificare la cerere (fără AI) — {monitor.local(now).strftime('%H:%M, %d.%m.%Y')}"]
    if not active:
        rows.append("\n✅ Nicio problemă găsită.")
    else:
        chei_noi = {p["cheie"] for p in noi}
        rows.append(f"\nProbleme deschise: {len(active)} (noi de la verificarea precedentă: {len(chei_noi)})")
        for grup, lst in pe_grupuri_p(active).items():
            rows.append(f"• {grup} ({len(lst)}):")
            rows += [f"   – {'🆕 ' if p['cheie'] in chei_noi else ''}{p['text']}" for p in lst[:MAX_EXEMPLE]]
            if len(lst) > MAX_EXEMPLE:
                rows.append(f"   … și încă {len(lst) - MAX_EXEMPLE} (în raportul zilei)")
    if rez:
        rows.append(f"\n✅ Rezolvate de la verificarea precedentă: {len(rez)}")
    rows.append("\nRaportul complet: data/rapoarte/verificare/" + monitor.local(now).strftime("%Y-%m-%d") + ".md")
    return "\n".join(rows)


def pe_grupuri_p(lista):
    g = {}
    for p in lista:
        g.setdefault(p["grup"], []).append(p)
    return g


def raport(P, noi, rep, rez, n_postari, now):
    rows = [f"# Verificare automată fără AI — {monitor.local(now).strftime('%d.%m.%Y %H:%M')} (ora Chișinăului)", "",
            f"Probleme active: {sum(not p['info'] for p in P.lista)} (noi: {len(noi)}, reamintite: {len(rep)}); "
            f"rezolvate: {len(rez)}; postări din canal verificate (26 h): {n_postari}.", ""]
    if not P.lista:
        rows.append("Nicio problemă găsită.")
    for grup, texte in pe_grupuri(P.lista).items():
        rows.append(f"## {grup} ({len(texte)})")
        rows += [f"- {t}" for t in texte] + [""]
    if rez:
        rows.append("## Rezolvate de la verificarea precedentă")
        rows += [f"- {r['grup']}: {r['text']}" for r in rez]
    return "\n".join(rows) + "\n"


def ruleaza(root=HERE, now=None, env=None, runs=None, prs=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    env = os.environ if env is None else env
    data_dir = env.get("MONITOR_DATA") or os.path.join(root, "data")
    state = monitor.load_json(env.get("VERIF_STATE") or os.path.join(root, "state", "state.json"), {})
    cfg = monitor.load_json(env.get("VERIF_CONFIG") or os.path.join(root, "config.json"), {})
    P = Probleme()
    verifica_actions(P, now, runs)
    verifica_oprit(P, state, now)
    verifica_teste(P, env)
    verifica_dosare(P, data_dir, now)
    n = verifica_postari(P, data_dir, now)
    verifica_surse(P, state, cfg, now)
    verifica_pr(P, now, prs)
    verifica_linkuri(P, data_dir, root)
    mem_path = env.get("VERIF_MEMORIE") or os.path.join(root, "state", "verificare_reguli.json")
    memorie = monitor.load_json(mem_path, {})
    noi, rep, rez = decide(P, memorie, now)
    return P, memorie, mem_path, noi, rep, rez, n, cfg, data_dir


def main():
    dry = "--dry-run" in sys.argv
    now = dt.datetime.now(dt.timezone.utc)
    P, memorie, mem_path, noi, rep, rez, n, cfg, data_dir = ruleaza(now=now)
    text = mesaj(noi, rep, rez, now)
    if "--la-cerere" in sys.argv:  # pornită de ea: răspunde mereu, cu toate problemele încă deschise
        text = mesaj_la_cerere(P, noi, rez, now)
    rap = raport(P, noi, rep, rez, n, now)
    print(rap)
    print("─── mesaj pentru canalul de ciorne ───\n" + (text or "(nimic nou: nu se trimite nimic)"))
    if dry:
        return 0
    d = os.path.join(data_dir, "rapoarte", "verificare")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, monitor.local(now).strftime("%Y-%m-%d") + ".md"), "w", encoding="utf-8") as f:
        f.write(rap)
    ok = True
    if text:
        from analiza.notifica import bucati  # noqa: E402
        admin_id = monitor.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
        tg = monitor.Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), admin_id, not admin_id,
                              os.environ.get("MONITOR_OUTBOX") or os.path.join(HERE, "outbox"))
        ok = all(tg.send(html.escape(p, quote=False)) for p in bucati(text))
    if ok:  # dacă trimiterea a eșuat, memoria nu se salvează: problemele se retrimit data viitoare
        monitor.save_json(mem_path, memorie)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
