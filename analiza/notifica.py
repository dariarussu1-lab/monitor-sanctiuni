"""Trimite un mesaj în canalul privat de ciorne (admin_chat_id din config.json).

Folosit de workflow-ul „analiza-critica” (pornit de analiza automată de dinainte de postări)
și de plasa de siguranță din workflow-ul monitorului. Textul vine din variabila MESAJ (text simplu).
Cheile problemelor deja semnalate (variabila CHEI, separate prin virgulă) se notează în
state/analiza_trimise.json, ca aceeași problemă să nu fie trimisă din nou la fiecare rulare.
"""
import datetime as dt
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import monitor  # noqa: E402

LIMITA = 3900  # Telegram acceptă 4096 de caractere într-un mesaj


def bucati(text, limita=LIMITA):
    """Împarte textul pe rânduri, fără să taie un rând la mijloc (decât dacă rândul singur e prea lung)."""
    parti, cur = [], ""
    for rand in text.split("\n"):
        while len(rand) > limita:
            if cur:
                parti.append(cur)
                cur = ""
            parti.append(rand[:limita])
            rand = rand[limita:]
        if len(cur) + len(rand) + 1 > limita:
            parti.append(cur)
            cur = rand
        else:
            cur = f"{cur}\n{rand}" if cur else rand
    if cur.strip():
        parti.append(cur)
    return parti


def noteaza(chei, cale):
    trimise = monitor.load_json(cale, {})
    acum = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    for k in chei:
        trimise[k] = acum
    os.makedirs(os.path.dirname(cale), exist_ok=True)
    with open(cale, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(trimise.items())), f, ensure_ascii=False, indent=1)


def main():
    text = (os.environ.get("MESAJ") or "").replace("\\n", "\n").strip()
    if not text:
        print("Mesaj gol: nu trimit nimic.")
        return 0
    cfg = monitor.load_json(os.path.join(HERE, "config.json"), {})
    admin_id = monitor.fix_chat_id(os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or cfg.get("admin_chat_id"))
    dry = "--dry-run" in sys.argv or not admin_id
    tg = monitor.Telegram(os.environ.get("TELEGRAM_BOT_TOKEN"), admin_id, dry,
                          os.environ.get("MONITOR_OUTBOX") or os.path.join(HERE, "outbox"))
    ok = all(tg.send(html.escape(p, quote=False)) for p in bucati(text))
    chei = [c.strip() for c in (os.environ.get("CHEI") or "").split(",") if c.strip()]
    if ok and chei and not dry:
        noteaza(chei, os.path.join(HERE, "state", "analiza_trimise.json"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
