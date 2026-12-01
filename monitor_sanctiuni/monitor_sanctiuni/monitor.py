#!/usr/bin/env python3
"""Monitorizare sancțiuni RM 2026 → canal Telegram închis.

Ce face, la fiecare rulare:
  1. Descarcă listele de sancțiuni configurate (UE, OFAC, Regatul Unit, Canada...),
     păstrează doar înregistrările care corespund persoanelor din persons.json
     (sau unui filtru de program/țară) și le compară cu instantaneul anterior:
     ADĂUGAT / MODIFICAT / ELIMINAT.
  2. Citește fluxuri RSS (Google News pe nume, StopFals, Cu Sens, EUR-Lex etc.)
     și reține articolele noi care menționează o persoană urmărită.
  3. Urmărește pagini web (Monitorul Oficial, SPCSB, Consiliul UE...) și
     semnalează când conținutul se schimbă, cu rândurile noi apărute.
  4. Trimite noutățile în canalul Telegram (bot administrator al canalului).

Fără TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID rulează în mod „dry-run”:
mesajele sunt afișate și salvate în outbox/, nimic nu e trimis.

Prima rulare pentru fiecare sursă creează doar instantaneul de bază (nu publică),
ca să nu inunde canalul cu tot istoricul.

Dependențe: numai biblioteca standard Python 3.9+.
"""
import argparse
import csv
import datetime as dt
import email.utils
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
UA = "sanctions-monitor/1.0 (+research; contact via config)"
TG_LIMIT = 4000

# ───────────────────────── normalizare și potrivirea numelor ─────────────────────────

_TRANSLATE = str.maketrans({"ş": "s", "ș": "s", "ţ": "t", "ț": "t", "ă": "a", "â": "a", "î": "i",
                            "ё": "е", "й": "и"})


def norm(s):
    s = (s or "").lower().translate(_TRANSLATE)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", s).strip()


class Matcher:
    """Potrivește o persoană dacă toate cuvintele unei variante apar ca un grup de cuvinte
    consecutive (în orice ordine) în text. Pentru numele din liste (câmp „nume”) e suficient
    ca toate cuvintele să fie prezente."""

    def __init__(self, persons):
        self.persons = persons
        self.variants = []
        for p in persons:
            for v in p["variants"]:
                toks = norm(v).split()
                if len(toks) >= 2:
                    self.variants.append((p, toks))
        self.ctx = {p["n"]: [norm(c) for c in p.get("context_required", [])] for p in persons}

    def in_name(self, name):
        """Pentru câmpul de nume al unei liste de sancțiuni."""
        toks = set(norm(name).split())
        return sorted({p["n"] for p, v in self.variants if set(v) <= toks})

    def in_text(self, text):
        """Pentru titluri și rezumate de știri: cuvinte vecine, în orice ordine."""
        toks = norm(text).split()
        nt = " " + " ".join(toks) + " "
        hits = set()
        for p, v in self.variants:
            k = len(v)
            target = sorted(v)
            for i in range(len(toks) - k + 1):
                if sorted(toks[i:i + k]) == target:
                    ctx = self.ctx.get(p["n"])
                    if not ctx or any(" " + c in nt for c in ctx):
                        hits.add(p["n"])
                    break
        return sorted(hits)

    def name_of(self, n):
        return next((p["name"] for p in self.persons if p["n"] == n), str(n))


# ───────────────────────── rețea ─────────────────────────

def fetch(url, timeout=60, retries=3):
    if url.startswith("file://"):
        with open(url[7:], "rb") as f:
            return f.read()
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 ** i)
    raise RuntimeError(f"descărcare eșuată {url}: {last}")


def strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ───────────────────────── parsere liste de sancțiuni ─────────────────────────
# Fiecare parser întoarce o listă de înregistrări:
#   {"id", "names": [...], "programme", "date", "details": {...}, "url"}

def parse_eu_fsf(data, cfg):
    root = strip_ns(ET.fromstring(data))
    out = []
    for e in root.iter("sanctionEntity"):
        names = [a.get("wholeName") for a in e.iter("nameAlias") if a.get("wholeName")]
        regs = [{"programme": r.get("programme"), "number": r.get("numberTitle"),
                 "date": r.get("publicationDate"), "url": r.get("publicationUrl")}
                for r in e.iter("regulation")]
        progs = sorted({r["programme"] for r in regs if r["programme"]})
        births = sorted({b.get("birthdate") for b in e.iter("birthdate") if b.get("birthdate")})
        remark = " ".join((x.text or "").strip() for x in e.iter("remark"))
        out.append({
            "id": "EU-" + (e.get("logicalId") or digest(names)),
            "names": names,
            "programme": ",".join(progs),
            "date": e.get("designationDate") or min((r["date"] or "" for r in regs), default=""),
            "details": {"acte": [r["number"] for r in regs if r["number"]], "nașteri": births,
                        "motivare": remark[:600]},
            "url": next((r["url"] for r in reversed(regs) if r["url"]), ""),
        })
    return out


def parse_ofac_csv(data, cfg):
    # sdn.csv: ent_num, SDN_Name, SDN_Type, Program, Title, Call_Sign, Vess_type, Tonnage, GRT,
    #          Vess_flag, Vess_owner, Remarks  (fără antet; „-0- ” = gol)
    out = []
    text = data.decode("latin-1")
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 12 or not row[0].strip().isdigit():
            continue
        clean = [c.strip() if c.strip() != "-0-" else "" for c in row]
        remarks = clean[11]
        aliases = re.findall(r"a\.k\.a\.\s*'([^']+)'", remarks)
        out.append({
            "id": "OFAC-" + clean[0],
            "names": [clean[1]] + aliases,
            "programme": clean[3],
            "date": "",
            "details": {"tip": clean[2], "observații": remarks[:600]},
            "url": "https://sanctionssearch.ofac.treas.gov/Details.aspx?id=" + clean[0],
        })
    return out


def parse_csv(data, cfg):
    """CSV generic cu antet (ex. Lista UK). În config: id_column, name_columns, programme_column,
    date_column, skip_rows, encoding."""
    text = data.decode(cfg.get("encoding", "utf-8-sig"), errors="replace")
    lines = text.splitlines()[cfg.get("skip_rows", 0):]
    rows = list(csv.DictReader(lines))
    grouped = {}
    for r in rows:
        rid = (r.get(cfg.get("id_column", ""), "") or "").strip() or digest(r)
        name = " ".join((r.get(c) or "").strip() for c in cfg["name_columns"]).strip()
        g = grouped.setdefault(rid, {"id": cfg["key"].upper() + "-" + rid, "names": [], "programme": "",
                                     "date": "", "details": {}, "url": cfg.get("record_url", "")})
        if name and name not in g["names"]:
            g["names"].append(name)
        if cfg.get("programme_column"):
            g["programme"] = (r.get(cfg["programme_column"]) or "").strip()
        if cfg.get("date_column"):
            g["date"] = (r.get(cfg["date_column"]) or "").strip()
        for c in cfg.get("detail_columns", []):
            if r.get(c):
                g["details"][c] = r[c].strip()[:400]
    return list(grouped.values())


def parse_canada_xml(data, cfg):
    root = strip_ns(ET.fromstring(data))
    out = []
    for rec in root.iter("record"):
        # Etichetele sunt bilingve, ex. „Country-Pays”, „LastName-NomDeFamille”: păstrăm partea engleză.
        f = {c.tag.split("-")[0]: (c.text or "").strip() for c in rec}
        name = " ".join(x for x in [f.get("GivenName", ""), f.get("LastName", "")] if x) or f.get("EntityOrShip", "")
        names = [name] + [a.strip() for a in re.split(r"[;,]", f.get("Aliases", "")) if a.strip()]
        rid = "CA-" + "-".join(x for x in [f.get("Country", ""), f.get("Schedule", ""), f.get("Item", "")] if x)
        if f.get("DateOfBirthOrShipBuildDate"):
            f["_dob"] = f["DateOfBirthOrShipBuildDate"]
        out.append({"id": rid if rid != "CA-" else "CA-" + digest(f), "names": names,
                    "programme": f.get("Country", ""), "date": f.get("DateOfListing", ""),  # noqa
                    "details": {"anexă": f.get("Schedule", ""), "poziție": f.get("Item", "")},
                    "url": cfg.get("record_url", "")})
    return out


PARSERS = {"eu_fsf_xml": parse_eu_fsf, "ofac_csv": parse_ofac_csv, "csv": parse_csv,
           "canada_xml": parse_canada_xml}


# ───────────────────────── tipuri de surse ─────────────────────────

def run_sanctions_list(src, matcher, state):
    data = fetch(src["url"], timeout=src.get("timeout", 180))
    records = PARSERS[src["parser"]](data, src)
    prog_filter = [p.lower() for p in src.get("programme_filter", [])]
    keep = {}
    for r in records:
        hits = sorted({n for nm in r["names"] for n in matcher.in_name(nm)})
        prog_hit = any(pf in (r["programme"] or "").lower() for pf in prog_filter)
        if hits or prog_hit:
            r["persons"] = hits
            r["hash"] = digest({k: r[k] for k in ("names", "programme", "date", "details")})
            keep[r["id"]] = r

    if len(keep) < src.get("expect_min", 0):
        # Protecție: prea puține potriviri înseamnă aproape sigur format schimbat sau descărcare ratată.
        raise RuntimeError(f"doar {len(keep)} înregistrări relevante (minim așteptat {src['expect_min']}); "
                           "verifică formatul listei; instantaneul anterior a fost păstrat")
    key = "list:" + src["key"]
    prev = state.get(key)
    state[key] = keep
    if prev is None:
        return [], f"{len(keep)} înregistrări relevante (instantaneu inițial, nimic publicat)"

    events = []
    for rid, r in keep.items():
        if rid not in prev:
            events.append(("ADĂUGARE", src, r, None))
        elif prev[rid].get("hash") != r["hash"]:
            events.append(("MODIFICARE", src, r, prev[rid]))
    for rid, r in prev.items():
        if rid not in keep:
            events.append(("ELIMINARE", src, r, None))
    return [fmt_list_event(e, matcher) for e in events], f"{len(keep)} relevante, {len(events)} schimbări"


def fmt_list_event(ev, matcher):
    kind, src, r, old = ev
    icon = {"ADĂUGARE": "🆕", "MODIFICARE": "✏️", "ELIMINARE": "❌"}[kind]
    who = ", ".join(matcher.name_of(n) for n in r.get("persons", []))
    lines = [f"{icon} <b>{esc(src['label'])}: {kind.lower()}</b>",
             f"Persoana: <b>{esc(who)}</b>" if who else
             f"Persoană din regim, <b>neinclusă încă în registru</b>: {esc(r['names'][0] if r['names'] else r['id'])}",
             f"Nume în listă: {esc('; '.join(r['names'][:4]))}"]
    if r.get("programme"):
        lines.append(f"Program/regim: {esc(r['programme'])}")
    if r.get("date"):
        lines.append(f"Data: {esc(r['date'])}")
    if old:
        changed = [k for k in ("names", "programme", "date", "details") if old.get(k) != r.get(k)]
        lines.append("Câmpuri schimbate: " + esc(", ".join(changed)))
        for k in ("details",):
            if k in changed:
                for dk, dv in (r.get(k) or {}).items():
                    if (old.get(k) or {}).get(dk) != dv:
                        lines.append(f"• {esc(dk)}: {esc(str(dv))[:500]}")
    if r.get("url"):
        lines.append(f'<a href="{esc(r["url"])}">Sursa oficială</a>')
    return {"type": "list", "persons": r.get("persons", []), "text": "\n".join(lines)}


def parse_feed(data):
    root = strip_ns(ET.fromstring(data))
    items = []
    for it in list(root.iter("item")) + list(root.iter("entry")):
        def t(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        link = t("link")
        if not link:
            el = it.find("link")
            link = el.get("href", "") if el is not None else ""
        src_el = it.find("source")
        items.append({"title": html.unescape(t("title")),
                      "summary": re.sub(r"<[^>]+>", " ", html.unescape(t("description") or t("summary"))),
                      "link": link, "guid": t("guid") or t("id") or link,
                      "date": t("pubDate") or t("published") or t("updated"),
                      "outlet": (src_el.text or "").strip() if src_el is not None and src_el.text else ""})
    return items


def feed_urls(src, persons):
    if src.get("per_person"):
        for p in persons:
            q = " OR ".join(f'"{v}"' for v in p["variants"][:3])
            yield p["n"], src["url"].format(q=urllib.parse.quote(q))
    else:
        yield None, src["url"]


def run_rss(src, matcher, state):
    key = "rss:" + src["key"]
    seen = state.setdefault(key, {"init": False, "ids": []})
    seen_set = set(seen["ids"])
    max_age = dt.timedelta(days=src.get("max_age_days", 7))
    now = dt.datetime.now(dt.timezone.utc)
    events, new_ids, errors = [], [], []
    for pn, url in feed_urls(src, matcher.persons):
        try:
            items = parse_feed(fetch(url))
        except Exception as e:  # noqa: BLE001
            errors.append(str(e)[:120])
            continue
        for it in items:
            iid = hashlib.sha1((it["guid"] or it["title"]).encode()).hexdigest()[:16]
            if iid in seen_set or iid in new_ids:
                continue
            new_ids.append(iid)
            if not seen["init"]:
                continue
            try:
                pub = email.utils.parsedate_to_datetime(it["date"]) if it["date"] else None
                if pub and pub.tzinfo is None:
                    pub = pub.replace(tzinfo=dt.timezone.utc)
            except Exception:  # noqa: BLE001
                pub = None
            if pub and now - pub > max_age:
                continue
            blob = it["title"] + " " + it["summary"]
            hits = matcher.in_text(blob)
            kw_hit = any(norm(k) in norm(blob) for k in src.get("keywords", []))
            if not hits and not kw_hit and not src.get("publish_all"):
                continue
            events.append({"type": "news", "persons": hits, "text": fmt_news(src, it, hits, matcher, pub)})
    first = not seen["init"]
    seen["ids"] = (seen["ids"] + new_ids)[-src.get("keep_ids", 20000):]
    seen["init"] = True
    note = f"{len(new_ids)} articole noi văzute, {len(events)} relevante"
    if first:
        note += " (instantaneu inițial, nimic publicat)"
    if errors:
        note += f"; {len(errors)} fluxuri cu eroare"
    return events, note


def fmt_news(src, it, hits, matcher, pub):
    who = ", ".join(matcher.name_of(n) for n in hits)
    lines = [f"📰 <b>{esc(src['label'])}</b>" + (f" · {esc(it['outlet'])}" if it["outlet"] else "")]
    if who:
        lines.append(f"Menționează: <b>{esc(who)}</b>")
    lines.append(f'<a href="{esc(it["link"])}">{esc(it["title"])}</a>')
    if pub:
        lines.append(pub.strftime("%d.%m.%Y %H:%M UTC"))
    return "\n".join(lines)


def page_text(data, cfg):
    s = data.decode(cfg.get("encoding", "utf-8"), errors="replace")
    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", s)
    if cfg.get("between"):
        a, b = cfg["between"]
        i = s.find(a)
        j = s.find(b, i + len(a)) if i >= 0 else -1
        if i >= 0:
            s = s[i:j if j > 0 else None]
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in s.splitlines()]
    ignore = [re.compile(x) for x in cfg.get("ignore_regex", [])]
    return [ln for ln in lines if len(ln) > 3 and not any(r.search(ln) for r in ignore)]


def run_page(src, matcher, state):
    lines = page_text(fetch(src["url"]), src)
    key = "page:" + src["key"]
    prev = state.get(key)
    h = digest(lines)
    state[key] = {"hash": h, "lines": lines[-3000:]}
    if prev is None:
        return [], f"{len(lines)} rânduri (instantaneu inițial)"
    if prev["hash"] == h:
        return [], "fără schimbări"
    old = set(prev.get("lines", []))
    added = [ln for ln in lines if ln not in old]
    if src.get("only_matching"):
        added = [ln for ln in added if matcher.in_text(ln)]
        if not added:
            return [], "schimbări fără persoane urmărite"
    hits = sorted({n for ln in added for n in matcher.in_text(ln)})
    body = "\n".join("• " + esc(ln[:300]) for ln in added[:12])
    more = f"\n… și încă {len(added) - 12} rânduri" if len(added) > 12 else ""
    txt = (f"🔎 <b>Pagină actualizată: {esc(src['label'])}</b>\n"
           + (f"Menționează: <b>{esc(', '.join(matcher.name_of(n) for n in hits))}</b>\n" if hits else "")
           + (body + more if added else "(conținut modificat, fără rânduri noi)") + "\n"
           + f'<a href="{esc(src["url"])}">Deschide pagina</a>')
    return [{"type": "page", "persons": hits, "text": txt}], f"{len(added)} rânduri noi"


RUNNERS = {"sanctions_list": run_sanctions_list, "rss": run_rss, "page": run_page}


# ───────────────────────── Telegram ─────────────────────────

def esc(s):
    return html.escape(str(s or ""), quote=True)


class Telegram:
    def __init__(self, token, chat_id, dry_run, outbox):
        self.token, self.chat_id = token, chat_id
        self.dry = dry_run or not (token and chat_id)
        self.outbox = outbox

    def send(self, text):
        if self.dry:
            os.makedirs(self.outbox, exist_ok=True)
            fn = os.path.join(self.outbox, dt.datetime.now().strftime("%Y%m%d") + ".txt")
            with open(fn, "a", encoding="utf-8") as f:
                f.write(text + "\n\n────────\n\n")
            print("[dry-run]\n" + text + "\n")
            return True
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        payload = urllib.parse.urlencode({"chat_id": self.chat_id, "text": text, "parse_mode": "HTML",
                                          "disable_web_page_preview": "true"}).encode()
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, data=payload)
                with urllib.request.urlopen(req, timeout=30) as r:
                    if json.load(r).get("ok"):
                        time.sleep(1.1)  # limita Telegram: ~20 mesaje/minut într-un canal
                        return True
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                if e.code == 429:
                    wait = json.loads(body).get("parameters", {}).get("retry_after", 5)
                    time.sleep(wait + 1)
                    continue
                print(f"Telegram {e.code}: {body}", file=sys.stderr)
                return False
            except Exception as e:  # noqa: BLE001
                print(f"Telegram: {e}", file=sys.stderr)
                time.sleep(2 ** attempt)
        return False


def chunk(messages, header, footer):
    """Grupează mesajele în blocuri sub limita Telegram."""
    out, cur = [], header
    for m in messages:
        piece = "\n\n" + m
        if len(cur) + len(piece) + len(footer) > TG_LIMIT and cur != header:
            out.append(cur + footer)
            cur = header + " (cont.)"
        cur += piece[:TG_LIMIT - len(header) - len(footer) - 20]
    if cur.strip() != header.strip():
        out.append(cur + footer)
    return out


# ───────────────────────── program principal ─────────────────────────

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--persons", default=os.path.join(HERE, "persons.json"))
    ap.add_argument("--state", default=os.path.join(HERE, "state", "state.json"))
    ap.add_argument("--only", help="rulează doar sursele cu aceste chei (separate prin virgulă)")
    ap.add_argument("--dry-run", action="store_true", help="nu trimite în Telegram, doar afișează")
    ap.add_argument("--test-telegram", action="store_true", help="trimite un mesaj de test și iese")
    a = ap.parse_args()

    cfg = load_json(a.config, {})
    persons = load_json(a.persons, [])
    matcher = Matcher(persons)
    state = load_json(a.state, {})
    chat_id = str(os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id") or "").strip()
    if chat_id.isdigit() and chat_id.startswith("100") and len(chat_id) >= 13:
        chat_id = "-" + chat_id  # ID-urile de canal au forma -100…; minusul se pierde ușor la copiere
    tg = Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), chat_id,
                  a.dry_run, os.path.join(HERE, "outbox"))

    if a.test_telegram:
        ok = tg.send("✅ Monitorizare sancțiuni RM: conexiune la canal verificată.")
        sys.exit(0 if ok else 1)

    only = set(a.only.split(",")) if a.only else None
    all_events, report = [], []
    for src in cfg.get("sources", []):
        if not src.get("enabled", True) or (only and src["key"] not in only):
            continue
        try:
            ev, note = RUNNERS[src["type"]](src, matcher, state)
            all_events += ev
            report.append(f"✓ {src['label']}: {note}")
        except Exception as e:  # noqa: BLE001
            report.append(f"⚠ {src['label']}: {e}"[:300])
    print("\n".join(report))

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
    footer = "\n\n<i>" + esc(cfg.get("footer", "")) + "</i>" if cfg.get("footer") else ""
    order = {"list": 0, "page": 1, "news": 2}
    all_events.sort(key=lambda e: order.get(e["type"], 9))
    sent_ok = True
    if all_events:
        if cfg.get("mode", "digest") == "individual":
            for e in all_events:
                sent_ok &= tg.send(e["text"] + footer)
        else:
            header = f"<b>Sancțiuni RM: {len(all_events)} noutăți</b> · {stamp}"
            for msg in chunk([e["text"] for e in all_events], header, footer):
                sent_ok &= tg.send(msg)
    errors = [r for r in report if r.startswith("⚠")]
    if errors and cfg.get("report_errors", True):
        tg.send("⚠ <b>Monitorizare: surse cu probleme</b>\n" + "\n".join(esc(x) for x in errors))

    if sent_ok:  # dacă trimiterea a eșuat, nu salvăm starea, ca să reîncercăm data viitoare
        os.makedirs(os.path.dirname(a.state), exist_ok=True)
        tmp = a.state + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, a.state)
    print(f"{len(all_events)} noutăți; stare {'salvată' if sent_ok else 'NEsalvată (eroare Telegram)'}")


if __name__ == "__main__":
    main()
