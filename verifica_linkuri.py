"""Verifică linkurile surselor din site (biografii, persoane conexe, organizații, conturi, fișe) și semnalează sursele moarte.

Rulare: din GitHub Actions („verifica-linkuri”), pentru că doar acolo există acces la internet. Rezultatul:
- data/rapoarte/linkuri.md (lista completă: moarte, blocate pentru roboți, funcționale);
- un mesaj scurt în canalul privat de ciorne (admin_chat_id), dacă e configurat.

„Moartă” = 404/410 sau domeniul nu mai există. Codurile 401/403/429 și erorile de rețea temporare înseamnă de obicei
că site-ul blochează roboții, nu că pagina lipsește: apar separat, de verificat manual doar dacă e nevoie.
"""
import concurrent.futures as cf
import datetime as dt
import glob
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONT = os.path.join(HERE, "site", "continut")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
BLOCKED = {401, 403, 405, 406, 429, 451, 503}
# Rețelele sociale răspund roboților cu 400/402/404 chiar pentru pagini care există (cer autentificare / JavaScript):
# nu le putem declara „moarte” automat, doar „de verificat manual”.
SOCIAL = ("facebook.com", "instagram.com", "tiktok.com", "linkedin.com", "x.com", "twitter.com", "youtube.com", "vk.com", "ok.ru")


def social(url):
    host = re.sub(r"^https?://(www\.|m\.)?", "", url).split("/")[0].lower()
    return any(host == d or host.endswith("." + d) for d in SOCIAL)


def _walk(obj, where, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "url" and isinstance(v, str) and v.startswith("http"):
                out.setdefault(v.replace("&amp;", "&"), set()).add(where)
            else:
                _walk(v, where, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, where, out)


def collect():
    """URL → locurile unde apare (ex. „biografie 05-evghenia-gutul”)."""
    out = {}
    for name, label in (("biografii.json", "biografie"), ("conexe.json", "persoană conexă"), ("organizatii.json", "organizație"), ("conturi.json", "conturi")):
        try:
            data = json.load(open(os.path.join(CONT, name), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            for pid, v in data.items():
                _walk(v, f"{label} {pid}", out)
        else:
            for p in data:
                _walk(p, f"{label} {p.get('id', '')}", out)
    for f in sorted(glob.glob(os.path.join(CONT, "fise", "*.html"))):
        pid = os.path.basename(f)[:-5]
        for u in set(re.findall(r'href="(https?://[^"#\s]+)', open(f, encoding="utf-8").read())):
            out.setdefault(u.replace("&amp;", "&"), set()).add(f"fișa {pid}")
    return out


def check(url):
    """('ok'|'moartă'|'blocată', detaliu)"""
    st, det = _check(url)
    if st == "moartă" and social(url) and det != "domeniul nu mai există":
        return "blocată", det + ", rețea socială: de verificat în browser"
    return st, det


def ascii_url(url):
    """Adresa cu litere ne-latine (ex. „prodviгаet”) codată %XX, ca urllib să o poată trimite (altfel UnicodeEncodeError)."""
    p = urllib.parse.urlsplit(url)
    host = p.hostname.encode("idna").decode() if p.hostname and not p.hostname.isascii() else p.netloc
    if p.port and host != p.netloc:
        host += f":{p.port}"
    q = lambda x: urllib.parse.quote(x, safe="/:@!$&'()*+,;=%~-._")  # noqa: E731
    return urllib.parse.urlunsplit((p.scheme, host, q(p.path), q(p.query), q(p.fragment)))


def _check(url):
    url = ascii_url(url)
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return "ok", str(r.status)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                if method == "HEAD":
                    continue  # unele site-uri răspund greșit la HEAD: confirmăm cu GET
                return "moartă", str(e.code)
            if method == "HEAD" and e.code in (400, 405, 501):
                continue
            return ("blocată" if e.code in BLOCKED else "moartă" if e.code >= 400 and e.code < 500 else "blocată"), str(e.code)
        except urllib.error.URLError as e:
            reason = e.reason
            if isinstance(reason, socket.gaierror):
                return "moartă", "domeniul nu mai există"
            return "blocată", str(reason)[:60]
        except Exception as e:  # noqa: BLE001
            return "blocată", type(e).__name__
    return "moartă", "404"


def main():
    urls = collect()
    res = {}
    with cf.ThreadPoolExecutor(12) as ex:
        for u, r in zip(urls, ex.map(check, urls)):
            res[u] = r
    dead = sorted(u for u, (s, _) in res.items() if s == "moartă")
    blocked = sorted(u for u, (s, _) in res.items() if s == "blocată")
    azi = dt.date.today().isoformat()
    lines = [f"# Verificarea linkurilor surselor ({azi})", "",
             f"{len(urls)} linkuri: {len(urls) - len(dead) - len(blocked)} funcționează, {len(dead)} moarte, "
             f"{len(blocked)} blocate pentru roboți (de obicei funcționează în browser).", "", "## Moarte (de înlocuit)", ""]
    lines += [f"- {u} ({res[u][1]}) · în: {', '.join(sorted(urls[u]))}" for u in dead] or ["- niciunul"]
    lines += ["", "## Blocate pentru roboți (de verificat manual, dacă e nevoie)", ""]
    lines += [f"- {u} ({res[u][1]}) · în: {', '.join(sorted(urls[u]))}" for u in blocked] or ["- niciunul"]
    os.makedirs(os.path.join(HERE, "data", "rapoarte"), exist_ok=True)
    with open(os.path.join(HERE, "data", "rapoarte", "linkuri.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[:3]))

    sys.argv = [sys.argv[0]]
    sys.path.insert(0, HERE)
    import monitor as m  # noqa: E402
    cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    admin_id = m.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
    if admin_id:
        tg = m.Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), admin_id, False, os.path.join(HERE, "outbox"))
        msg = (f"🔗 <b>Verificarea surselor ({azi})</b>\n{len(urls)} linkuri: {len(dead)} moarte, {len(blocked)} blocate pentru roboți.\n"
               + "".join(f'\n• <a href="{m.esc(u)}">{m.esc(u[:70])}</a> ({m.esc(", ".join(sorted(urls[u]))[:80])})'
                         for u in dead[:15])
               + (f"\n… și încă {len(dead) - 15}" if len(dead) > 15 else "")
               + "\n\nLista completă: data/rapoarte/linkuri.md")
        tg.send(msg)


if __name__ == "__main__":
    main()
