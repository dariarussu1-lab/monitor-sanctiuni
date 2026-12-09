"""Șterge o postare greșită din canalul public Telegram (cerut de utilizatoare 09.12.2026).

Se pornește din GitHub: un issue deschis DOAR de proprietara repo-ului, cu titlul „Șterge postarea…”, iar în text:
    contine: un fragment din textul postării (obligatoriu, ca să nu se șteargă altă postare)
    id: numărul mesajului (opțional; fără el se caută printre ultimele postări ale canalului)

Siguranța: înainte de ștergere, botul redirecționează mesajul în canalul de ciorne ca să-i citească textul; șterge
doar dacă textul conține fragmentul dat, apoi șterge și copia din ciorne. Cel mult 3 mesaje pe cerere (fotografia și
textul aceleiași rulări pot fi două mesaje). Rezultatul: comentariu în issue și o notă în canalul de ciorne.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import monitor as m  # noqa: E402

MAX_DELETE = 3
SCAN = 60  # câte mesaje în urmă se caută fără număr


def parse_request(body):
    """Câmpurile „contine:” și „id:” din textul issue-ului."""
    out = {"contine": "", "id": None}
    for line in (body or "").splitlines():
        k, _, v = line.partition(":")
        k, v = m.norm(k), v.strip()
        if k in ("contine", "fragment", "text") and v:
            out["contine"] = v
        elif k in ("id", "mesaj", "numar") and v:
            v = v.rstrip("/").rsplit("/", 1)[-1]  # merge și linkul t.me/c/<canal>/<număr>
            if v.isdigit():
                out["id"] = int(v)
    return out


def matches(msg, fragment):
    txt = (msg or {}).get("text") or (msg or {}).get("caption") or ""
    return bool(fragment) and m.norm(fragment) in m.norm(txt)


def peek(bot, src_chat, admin_chat, mid):
    """Textul mesajului `mid` din canalul public: îl redirecționează în ciorne, citește, apoi șterge copia.
    Întoarce mesajul (dict) sau None dacă nu există sau nu se poate redirecționa."""
    bot.last_error = ""
    res = bot.api("forwardMessage", {"chat_id": admin_chat, "from_chat_id": src_chat, "message_id": mid,
                                     "disable_notification": True})
    if res:
        bot.api("deleteMessage", {"chat_id": admin_chat, "message_id": res.get("message_id")})
    return res


def exists(bot, src_chat, admin_chat, mid, window=10):
    """Există un mesaj între `mid` și `mid + window`? („can't be forwarded” = există, dar e mesaj de serviciu)"""
    for d in range(window):
        if peek(bot, src_chat, admin_chat, mid + d) or "can't be forwarded" in (getattr(bot, "last_error", "") or ""):
            return True
    return False


def candidates(state, req, bot, src_chat, admin_chat):
    """Numerele de mesaj de verificat, de la cel mai nou spre cel mai vechi."""
    if req["id"]:
        return [req["id"]]
    known = [p["id"] for p in state.get("postari_canal", []) if p.get("id")]
    if known:
        top = max(known) + 5
    else:
        # fără evidență (postări de dinainte de 09.12.2026): cel mai mare 2^k la care mai există mesaje (golurile lăsate
        # de mesajele șterse sunt sărite cu o fereastră de 10), apoi căutare binară până la primul număr fără mesaje
        lo = 0
        for k in range(1, 21):
            if exists(bot, src_chat, admin_chat, 2 ** k):
                lo = 2 ** k
            elif lo:
                break
        hi = lo * 2 if lo else 2
        while hi - lo > 10:
            mid = (lo + hi) // 2
            if exists(bot, src_chat, admin_chat, mid):
                lo = mid
            else:
                hi = mid
        top = hi + 10
    return list(range(top, max(0, top - SCAN), -1))


def run(req, cfg, state, bot):
    if not req["contine"] or len(m.norm(req["contine"])) < 8:
        return False, "Lipsește fragmentul din text („contine: …”, cel puțin câteva cuvinte). Nu am șters nimic."
    src = m.fix_chat_id(os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id"))
    adm = m.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
    if not (src and adm):
        return False, "Lipsește canalul public sau canalul de ciorne din config. Nu am șters nimic."
    deleted = []
    for mid in candidates(state, req, bot, src, adm):
        msg = peek(bot, src, adm, mid)
        if msg and matches(msg, req["contine"]):
            if bot.api("deleteMessage", {"chat_id": src, "message_id": mid}):
                deleted.append(mid)
            if len(deleted) >= MAX_DELETE or req["id"]:
                break
    if not deleted:
        return False, ("Nu am găsit în canalul public o postare care să conțină „" + req["contine"] + "”"
                       + (f" la numărul {req['id']}" if req["id"] else f" printre ultimele {SCAN} mesaje")
                       + ", sau Telegram nu a permis ștergerea. Nu am șters nimic.")
    return True, (f"Am șters din canalul public {len(deleted)} "
                  f"{'mesaj' if len(deleted) == 1 else 'mesaje'} (nr. {', '.join(map(str, deleted))}) "
                  f"care conțineau „{req['contine']}”.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", required=True, help="fișierul evenimentului GitHub (issue deschis)")
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--state", default=os.path.join(HERE, "state", "state.json"))
    ap.add_argument("--rezumat", default="/tmp/rezumat.md")
    a = ap.parse_args()
    ev = json.load(open(a.issue, encoding="utf-8"))
    req = parse_request((ev.get("issue") or {}).get("body", ""))
    cfg = m.load_json(a.config, {})
    state = m.load_json(a.state, {})
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        ok, msg = False, "Lipsește cheia botului (TELEGRAM_BOT_TOKEN). Nu am șters nimic."
    else:
        bot = m.Telegram(token, "", False, "")
        ok, msg = run(req, cfg, state, bot)  # starea nu se salvează (o scrie doar monitorizarea)
        adm = m.fix_chat_id(cfg.get("admin_chat_id"))
        if adm:
            m.Telegram(token, adm, False, "").send(("🗑 " if ok else "⚠️ ") + m.esc(msg))
    with open(a.rezumat, "w", encoding="utf-8") as f:
        f.write(msg + "\n")
    print(msg)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
